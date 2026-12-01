use serde_json::{json, Value};
use std::{
    collections::HashMap,
    fs,
    io::{BufRead, BufReader, Write},
    path::{Path, PathBuf},
    process::{Child, ChildStdin, Command, Stdio},
    sync::{
        atomic::{AtomicU64, Ordering},
        mpsc, Arc, Mutex,
    },
    time::Duration,
};
use tauri::{AppHandle, Emitter, Manager};

type Reply = Result<Value, String>;
type Pending = Arc<Mutex<HashMap<u64, mpsc::Sender<Reply>>>>;

struct Process {
    child: Child,
    input: ChildStdin,
    pending: Pending,
}

pub struct Sidecar {
    app: Option<AppHandle>,
    resource_dir: PathBuf,
    data: PathBuf,
    process: Mutex<Option<Process>>,
    id: AtomicU64,
    downloader: Mutex<Option<Child>>,
    pub file_actions: Mutex<()>,
}

const EVENTS: &[&str] = &[
    "engine_ready",
    "scan_progress",
    "import_progress",
    "photo_ready",
    "moment_updated",
    "job_error",
    "job_completed",
];

impl Sidecar {
    pub fn new(app: AppHandle) -> Result<Self, String> {
        let data = app.path().app_data_dir().map_err(|e| e.to_string())?;
        let resources = app.path().resource_dir().map_err(|e| e.to_string())?;
        Self::with_runtime(Some(app), data, resources)
    }

    fn with_runtime(
        app: Option<AppHandle>,
        data: PathBuf,
        resource_dir: PathBuf,
    ) -> Result<Self, String> {
        fs::create_dir_all(data.join("temp")).map_err(|e| e.to_string())?;
        Ok(Self {
            app,
            resource_dir,
            data: data.canonicalize().map_err(|e| e.to_string())?,
            process: Mutex::new(None),
            id: AtomicU64::new(1),
            downloader: Mutex::new(None),
            file_actions: Mutex::new(()),
        })
    }

    fn layout(&self) -> Result<(PathBuf, PathBuf, PathBuf, PathBuf, PathBuf), String> {
        let resources = &self.resource_dir;
        let packaged = resources.join("engine-runtime");
        if packaged.join("engine/worker.py").is_file() {
            return Ok((
                packaged.join("python/bin/python3"),
                packaged.join("engine/worker.py"),
                packaged.join("models/manifest.json"),
                packaged.join("exiftool/exiftool"),
                packaged.join("momentcull-heif"),
            ));
        }
        if cfg!(debug_assertions) {
            let repo = Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../..")
                .canonicalize()
                .map_err(|e| e.to_string())?;
            let exiftool = if cfg!(target_arch = "aarch64") {
                "/opt/homebrew/bin/exiftool"
            } else {
                "/usr/local/bin/exiftool"
            };
            return Ok((
                repo.join(".venv/bin/python"),
                repo.join("engine/worker.py"),
                repo.join("models/manifest.json"),
                PathBuf::from(exiftool),
                repo.join(".build/momentcull-heif"),
            ));
        }
        Err("MomentCull's embedded engine runtime is missing. Reinstall the app bundle.".into())
    }

    fn configured(
        &self,
        analysis: bool,
        destination: Option<&std::path::Path>,
    ) -> Result<Command, String> {
        let (python, worker, manifest, exiftool, heif) = self.layout()?;
        let mut cmd = if analysis && cfg!(target_os = "macos") {
            let mut process = Command::new("/usr/bin/sandbox-exec");
            let writable =
                serde_json::to_string(self.data.to_str().ok_or("Invalid app data path")?)
                    .map_err(|e| e.to_string())?;
            let export = if let Some(path) = destination {
                let exact = serde_json::to_string(path.to_str().ok_or("Invalid export folder")?)
                    .map_err(|e| e.to_string())?;
                format!(" (subpath {exact})")
            } else {
                String::new()
            };
            let profile=format!("(version 1) (allow default) (deny network*) (deny file-write*) (allow file-write* (subpath {writable}){export} (literal \"/dev/null\"))");
            process.arg("-p").arg(profile).arg(python);
            process
        } else {
            Command::new(python)
        };
        cmd.arg("-B")
            .arg(worker)
            .arg("--data")
            .arg(&self.data)
            .env("MOMENTCULL_MANIFEST", manifest)
            .env("MOMENTCULL_EXIFTOOL", exiftool)
            .env("MOMENTCULL_HEIF_DECODER", heif)
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .env_remove("PYTHONPATH")
            .env("_TMP_DIR", self.data.join("temp"))
            .env("TMPDIR", self.data.join("temp"))
            .env("MPLCONFIGDIR", self.data.join("temp"))
            .env("KERAS_HOME", self.data.join("temp"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::inherit());
        Ok(cmd)
    }

    fn start(&self) -> Result<Process, String> {
        let mut child = self
            .configured(true, None)?
            .spawn()
            .map_err(|e| format!("Starting local engine: {e}"))?;
        let output = child.stdout.take().ok_or("No worker output")?;
        let input = child.stdin.take().ok_or("No worker input")?;
        let pending: Pending = Arc::new(Mutex::new(HashMap::new()));
        let reader_pending = pending.clone();
        let app = self.app.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Ok(value) = serde_json::from_str::<Value>(&line) {
                    if value["v"] != 1 {
                        continue;
                    }
                    if let Some(event) = value["event"].as_str() {
                        if EVENTS.contains(&event) {
                            if let Some(app) = &app {
                                let _ = app.emit(event, &value["data"]);
                            }
                        }
                    } else if let Some(id) = value["id"].as_u64() {
                        if let Some(sender) = reader_pending.lock().unwrap().remove(&id) {
                            let reply = if value["ok"].as_bool() == Some(true) {
                                Ok(value["result"].clone())
                            } else {
                                Err(value["error"].as_str().unwrap_or("Engine error").to_owned())
                            };
                            let _ = sender.send(reply);
                        }
                    }
                }
            }
            for (_, sender) in reader_pending.lock().unwrap().drain() {
                let _ = sender.send(Err(
                    "Local engine stopped. The next action will restart it.".into(),
                ));
            }
        });
        Ok(Process {
            child,
            input,
            pending,
        })
    }

    pub fn export(&self, job: &str, destination: &std::path::Path) -> Result<(), String> {
        let status = self
            .configured(true, Some(destination))?
            .arg("--export")
            .arg(job)
            .arg("--destination")
            .arg(destination)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .status()
            .map_err(|e| e.to_string())?;
        if status.success() {
            Ok(())
        } else {
            Err(format!("Export worker exited with {status}"))
        }
    }

    pub fn call(&self, op: &str, args: Value) -> Reply {
        let (sender, reader) = mpsc::channel();
        let id = self.id.fetch_add(1, Ordering::Relaxed);
        let pending = {
            let mut slot = self.process.lock().unwrap();
            let dead = slot
                .as_mut()
                .map(|p| p.child.try_wait().ok().flatten().is_some())
                .unwrap_or(true);
            if dead {
                *slot = Some(self.start()?);
            }
            let process = slot.as_mut().unwrap();
            process.pending.lock().unwrap().insert(id, sender);
            let request = json!({"v":1,"id":id,"op":op,"args":args});
            if let Err(e) = writeln!(process.input, "{request}").and_then(|_| process.input.flush())
            {
                process.pending.lock().unwrap().remove(&id);
                return Err(format!("Local worker IPC: {e}"));
            }
            process.pending.clone()
        };
        match reader.recv_timeout(Duration::from_secs(180)) {
            Ok(reply) => reply,
            Err(_) => {
                pending.lock().unwrap().remove(&id);
                Err("The local engine did not respond. Check its progress before retrying.".into())
            }
        }
    }

    pub fn install(&self, model: &str) -> Reply {
        if !["face", "dino", "quality", "aesthetic"].contains(&model) {
            return Err("Unknown model ID".into());
        }
        {
            let mut download = self.downloader.lock().unwrap();
            if download.is_some() {
                return Err("A model download is already active".into());
            }
            let mut child = self
                .configured(false, None)?
                .arg("--install")
                .arg(model)
                .env_remove("HTTP_PROXY")
                .env_remove("HTTPS_PROXY")
                .spawn()
                .map_err(|e| e.to_string())?;
            let output = child.stdout.take().ok_or("No downloader output")?;
            *download = Some(child);
            drop(download);
            for line in BufReader::new(output).lines().map_while(Result::ok) {
                if let Ok(msg) = serde_json::from_str::<Value>(&line) {
                    if msg["v"] == 1 && msg["event"] == "scan_progress" {
                        if let Some(app) = &self.app {
                            let _ = app.emit("scan_progress", &msg["data"]);
                        }
                    }
                }
            }
        }
        let mut child = self
            .downloader
            .lock()
            .unwrap()
            .take()
            .ok_or("Download was cancelled")?;
        if !child.wait().map_err(|e| e.to_string())?.success() {
            return Err(
                "Model download failed or was cancelled. Check the network and retry.".into(),
            );
        }
        self.call("verify_models", json!({}))
    }

    pub fn cancel_download(&self) -> Reply {
        let mut download = self.downloader.lock().unwrap();
        if let Some(child) = download.as_mut() {
            child.kill().map_err(|e| e.to_string())?;
        }
        Ok(json!(true))
    }

    pub fn stop(&self) {
        let _ = self.cancel_download();
        if let Some(mut proc) = self.process.lock().unwrap().take() {
            let _ = proc.child.kill();
            let _ = proc.child.wait();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::native_files;

    struct FixtureDirectory(PathBuf);
    impl Drop for FixtureDirectory {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    #[ignore = "requires the assembled release app and verified model fixtures"]
    fn packaged_engine_end_to_end_offline() {
        let project = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../..")
            .canonicalize()
            .unwrap();
        let bundle = project.join("artifacts/MomentCull.app/Contents/Resources");
        let temp =
            std::env::temp_dir().join(format!("momentcull-bundle-qa-{}", std::process::id()));
        fs::create_dir_all(&temp).unwrap();
        let temp = FixtureDirectory(temp.canonicalize().unwrap());
        let data = temp.0.join("user-data");
        let input = temp.0.join("photos");
        fs::create_dir_all(&input).unwrap();
        let real_models = project.join(".build/models");
        let status = Command::new("/usr/bin/ditto")
            .arg(real_models)
            .arg(data.join("models"))
            .status()
            .unwrap();
        assert!(status.success());
        let prepare = Command::new(project.join(".venv/bin/python"))
            .arg(project.join("tests/e2e/prepare_library.py"))
            .arg(&input)
            .status()
            .unwrap();
        assert!(prepare.success());
        fs::copy(
            input.join("portrait-01.jpg"),
            input.join("portrait-copy.jpg"),
        )
        .unwrap();

        let engine = Sidecar::with_runtime(None, data, bundle).unwrap();
        let models = engine.call("verify_models", json!({})).unwrap();
        assert!(models
            .as_array()
            .unwrap()
            .iter()
            .all(|x| x["installed"] == true));
        let session = engine
            .call(
                "import_folder",
                json!({"root":input,"name":"Native offline fixture","scan":true}),
            )
            .unwrap();
        let sid = session["session"]["id"].as_str().unwrap();
        for _ in 0..600 {
            let jobs = engine.call("list_jobs", json!({"sid":sid})).unwrap();
            match jobs[0]["status"].as_str() {
                Some("completed") => break,
                Some("error") => panic!("Analysis job failed: {jobs}"),
                _ => std::thread::sleep(Duration::from_millis(150)),
            }
        }
        let jobs = engine.call("list_jobs", json!({"sid":sid})).unwrap();
        assert_eq!(jobs[0]["status"], "completed");
        let moments = engine.call("list_moments", json!({"sid":sid})).unwrap();
        assert_eq!(moments["items"].as_array().unwrap().len(), 3);
        let photos = engine.call("list_photos", json!({"sid":sid})).unwrap();
        let rows = photos["items"].as_array().unwrap();
        assert_eq!(rows.len(), 6);
        assert!(rows
            .iter()
            .all(|row| row["score"].is_number() && row["ai_status"] != "error"));
        let ids = vec![&rows[0]["id"], &rows[1]["id"]];
        let compare = engine
            .call("compare_photos", json!({"sid":sid,"ids":ids}))
            .unwrap();
        assert_eq!(compare.as_array().unwrap().len(), 2);
        assert!(compare[0]["analysis"]["roi"]["faces"].is_array());
        let pid = &rows[1]["id"];
        let full = engine
            .call("get_thumbnail", json!({"pid":pid,"full":true}))
            .unwrap();
        assert!(full["url"].as_str().unwrap().starts_with("data:image/png"));
        let grouping = engine
            .call("similarity_groups", json!({"sid":sid}))
            .unwrap();
        assert_eq!(grouping["pending"], 0);
        assert_eq!(grouping["counts"]["exact_groups"], 1);
        assert!(grouping["groups"]
            .as_array()
            .unwrap()
            .iter()
            .all(|group| group["minimum"].as_f64().unwrap() >= 90.0));
        let exact = grouping["exact"][0]["ranked"].as_array().unwrap();
        let found = engine
            .call("similarity_find", json!({"sid":sid,"pid":exact[0]}))
            .unwrap();
        assert!(found
            .as_array()
            .unwrap()
            .iter()
            .any(|item| item["photo"]["id"] == exact[1] && item["score"] == 100.0));
        let destination = temp.0.join("Selected_Photos");
        fs::create_dir(&destination).unwrap();
        let export_id = &rows[0]["id"];
        engine
            .call(
                "export_selection",
                json!({"sid":sid,"action":"toggle","ids":[export_id]}),
            )
            .unwrap();
        let plan = engine
            .call(
                "export_preview",
                json!({"sid":sid,"destination":destination}),
            )
            .unwrap();
        assert_eq!(plan["count"], 1);
        let export = engine
            .call(
                "export_start",
                json!({"sid":sid,"destination":destination,"token":plan["token"]}),
            )
            .unwrap();
        engine
            .export(export.as_str().unwrap(), &destination)
            .unwrap();
        let history = engine.call("export_history", json!({"sid":sid})).unwrap();
        assert_eq!(history[0]["status"], "completed");
        let original = Path::new(rows[0]["path"].as_str().unwrap());
        assert_eq!(
            fs::read(destination.join(original.file_name().unwrap())).unwrap(),
            fs::read(original).unwrap()
        );
        assert_eq!(
            engine
                .call("selection_summary", json!({"sid":sid}))
                .unwrap(),
            json!([export_id])
        );
        let options = json!({"scope":"session","exact":true,"threshold":90});
        let selected = engine
            .call(
                "similarity_select",
                json!({"sid":sid,"options":options,"action":"exact","top":1}),
            )
            .unwrap();
        assert_eq!(selected, json!([exact[1]]));
        let file = rows.iter().find(|item| item["id"] == selected[0]).unwrap();
        let photo = Path::new(file["path"].as_str().unwrap());
        let before = fs::read(photo).unwrap();
        let plan = engine
            .call(
                "preview_trash",
                json!({"sid":sid,"ids":selected,"similarity":options}),
            )
            .unwrap();
        assert_eq!(plan["count"], 1);
        assert!(photo.is_file());
        let result =
            native_files::confirm(&engine, json!({"token":plan["token"],"ack":true})).unwrap();
        assert_eq!(result[0]["status"], "trashed");
        assert!(!photo.exists());
        assert!(native_files::confirm(&engine, json!({"token":plan["token"],"ack":true})).is_err());
        let record = engine.call("trash_journal", json!({"sid":sid})).unwrap();
        let restored = native_files::restore(
            &engine,
            json!({"operation":record[0]["operation_id"],"entry":record[0]["entry_id"]}),
        )
        .unwrap();
        assert_eq!(restored["status"], "restored");
        assert_eq!(fs::read(photo).unwrap(), before);
        let after = engine.call("list_photos", json!({"sid":sid})).unwrap();
        assert_eq!(after["items"].as_array().unwrap().len(), 6);
        engine.stop();
        eprintln!("Packaged runtime: verified models, six real images, 3 moments, compare, similarity, guarded native Trash and byte-identical restore");
    }
}
