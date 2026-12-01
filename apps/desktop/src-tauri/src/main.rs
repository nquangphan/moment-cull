#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod native_files;
mod sidecar;

use serde::Deserialize;
use serde_json::{json, Value};
use std::{collections::HashSet, path::PathBuf, sync::Mutex};
use tauri::menu::{AboutMetadata, Menu, PredefinedMenuItem, Submenu, WINDOW_SUBMENU_ID};
use tauri::{AppHandle, Emitter, Manager, State, WindowEvent};
use tauri_plugin_dialog::DialogExt;

#[derive(Default)]
struct Grants(Mutex<HashSet<PathBuf>>);

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    v: u8,
    op: String,
    args: Value,
}

const COMMANDS: &[&str] = &[
    "create_session",
    "import_folder",
    "list_sessions",
    "rename_session",
    "remove_session",
    "list_moments",
    "list_photos",
    "get_photo_detail",
    "get_thumbnail",
    "start_scan",
    "pause_scan",
    "resume_scan",
    "cancel_scan",
    "list_jobs",
    "regroup",
    "split_moment",
    "merge_moments",
    "set_cover",
    "set_decisions",
    "select_candidates",
    "compare_photos",
    "similarity_settings",
    "similarity_counts",
    "similarity_groups",
    "refresh_rankings",
    "similarity_find",
    "similarity_scan",
    "similarity_edit",
    "similarity_select",
    "selection_summary",
    "export_selection",
    "export_preview",
    "export_start",
    "export_history",
    "export_items",
    "export_cancel",
    "export_open",
    "preview_trash",
    "confirm_trash",
    "restore_files",
    "trash_journal",
    "rescan",
    "relink",
    "undo",
    "get_settings",
    "update_settings",
    "list_models",
    "install_model",
    "cancel_model",
    "verify_models",
    "clear_cache",
];

fn grant(app: &AppHandle, path: PathBuf) -> Result<PathBuf, String> {
    let canonical = path.canonicalize().map_err(|e| e.to_string())?;
    if !canonical.is_dir() {
        return Err("Select or drop a folder".into());
    }
    app.state::<Grants>()
        .0
        .lock()
        .unwrap()
        .insert(canonical.clone());
    Ok(canonical)
}

#[tauri::command]
async fn choose_folder(app: AppHandle, export: Option<bool>) -> Result<Option<PathBuf>, String> {
    let (send, receive) = std::sync::mpsc::channel();
    app.dialog()
        .file()
        .set_title(if export == Some(true) {
            "Chọn thư mục xuất ảnh · Selected_Photos"
        } else {
            "Chọn thư mục ảnh"
        })
        .pick_folder(move |path| {
            let _ = send.send(path);
        });
    let owner = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        match receive.recv().map_err(|e| e.to_string())? {
            Some(path) => grant(&owner, path.into_path().map_err(|e| e.to_string())?).map(Some),
            None => Ok(None),
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

fn ensure_writable(path: &std::path::Path) -> Result<(), String> {
    use std::os::unix::ffi::OsStrExt;
    unsafe extern "C" {
        fn access(path: *const std::ffi::c_char, mode: std::ffi::c_int) -> std::ffi::c_int;
    }
    let path = std::ffi::CString::new(path.as_os_str().as_bytes()).map_err(|e| e.to_string())?;
    if unsafe { access(path.as_ptr(), 3) } != 0 {
        return Err(format!(
            "Export folder is not writable: {}",
            std::io::Error::last_os_error()
        ));
    }
    Ok(())
}

#[tauri::command]
async fn rpc(request: Request, app: AppHandle, grants: State<'_, Grants>) -> Result<Value, String> {
    if request.v != 1 || !COMMANDS.contains(&request.op.as_str()) || !request.args.is_object() {
        return Err("Unsupported request version or command".into());
    }
    if serde_json::to_vec(&request.args)
        .map_err(|e| e.to_string())?
        .len()
        > 4 * 1024 * 1024
    {
        return Err("Request exceeded the maximum size".into());
    }
    if ["create_session", "import_folder", "relink"].contains(&request.op.as_str()) {
        let root = request.args["root"]
            .as_str()
            .ok_or("Choose a folder first")?;
        if !grants.0.lock().unwrap().contains(&PathBuf::from(root)) {
            return Err(
                "Choose the session folder through the native picker or drop it on the workspace"
                    .into(),
            );
        }
    }
    if ["export_preview", "export_start"].contains(&request.op.as_str()) {
        let path = PathBuf::from(
            request.args["destination"]
                .as_str()
                .ok_or("Choose an export folder")?,
        );
        if !grants.0.lock().unwrap().contains(&path)
            || path.canonicalize().map_err(|e| e.to_string())? != path
        {
            return Err("Choose the current export folder through the native picker".into());
        }
        ensure_writable(&path)?;
    }
    tauri::async_runtime::spawn_blocking(move || {
        let engine = app.state::<sidecar::Sidecar>();
        let _safety_guard = if [
            "confirm_trash",
            "restore_files",
            "remove_session",
            "relink",
            "set_decisions",
            "similarity_edit",
            "similarity_settings",
            "regroup",
            "split_moment",
            "merge_moments",
            "set_cover",
            "undo",
        ]
        .contains(&request.op.as_str())
        {
            Some(
                engine
                    .file_actions
                    .lock()
                    .map_err(|_| "File operation lock unavailable")?,
            )
        } else {
            None
        };
        match request.op.as_str() {
            "confirm_trash" => {
                let result = native_files::confirm(&engine, request.args)?;
                for entry in result.as_array().into_iter().flatten() {
                    let _ = app.emit("trash_result", entry);
                }
                Ok(result)
            }
            "restore_files" => {
                let result = native_files::restore(&engine, request.args)?;
                let _ = app.emit("trash_result", &result);
                Ok(result)
            }
            "export_start" => {
                let destination = PathBuf::from(
                    request.args["destination"]
                        .as_str()
                        .ok_or("Choose an export folder")?,
                );
                let id = engine.call("export_start", request.args)?;
                let job = id
                    .as_str()
                    .ok_or("Export worker returned an invalid job")?
                    .to_owned();
                let owner = app.clone();
                tauri::async_runtime::spawn_blocking(move || {
                    let engine = owner.state::<sidecar::Sidecar>();
                    if let Err(error) = engine.export(&job, &destination) {
                        let _ = engine.call("export_failed", json!({"job":job,"error":error}));
                    }
                });
                Ok(id)
            }
            "export_open" => {
                let jobs = engine.call("export_history", json!({"sid":request.args["sid"]}))?;
                let job = jobs
                    .as_array()
                    .and_then(|jobs| jobs.iter().find(|row| row["id"] == request.args["job"]))
                    .ok_or("Export job not found")?;
                let path = PathBuf::from(
                    job["destination"]
                        .as_str()
                        .ok_or("Export folder not found")?,
                );
                if path.canonicalize().map_err(|e| e.to_string())? != path || !path.is_dir() {
                    return Err("Export folder no longer available".into());
                }
                std::process::Command::new("/usr/bin/open")
                    .arg(&path)
                    .spawn()
                    .map_err(|e| e.to_string())?;
                Ok(json!(true))
            }
            "install_model" => {
                engine.install(request.args["model"].as_str().ok_or("Select a model")?)
            }
            "cancel_model" => engine.cancel_download(),
            _ => engine.call(&request.op, request.args),
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

fn vietnamese_menu(app: &AppHandle) -> tauri::Result<Menu<tauri::Wry>> {
    let about = AboutMetadata {
        name: Some("MomentCull".into()),
        version: Some(app.package_info().version.to_string()),
        ..Default::default()
    };
    let app_menu = Submenu::with_items(
        app,
        "MomentCull",
        true,
        &[
            &PredefinedMenuItem::about(app, Some("Giới thiệu MomentCull"), Some(about))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::services(app, Some("Dịch vụ"))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::hide(app, Some("Ẩn MomentCull"))?,
            &PredefinedMenuItem::hide_others(app, Some("Ẩn ứng dụng khác"))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::quit(app, Some("Thoát MomentCull"))?,
        ],
    )?;
    let file = Submenu::with_items(
        app,
        "Tệp",
        true,
        &[&PredefinedMenuItem::close_window(app, Some("Đóng cửa sổ"))?],
    )?;
    let edit = Submenu::with_items(
        app,
        "Chỉnh sửa",
        true,
        &[
            &PredefinedMenuItem::undo(app, Some("Hoàn tác"))?,
            &PredefinedMenuItem::redo(app, Some("Làm lại"))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::cut(app, Some("Cắt"))?,
            &PredefinedMenuItem::copy(app, Some("Sao chép"))?,
            &PredefinedMenuItem::paste(app, Some("Dán"))?,
            &PredefinedMenuItem::select_all(app, Some("Chọn tất cả"))?,
        ],
    )?;
    let view = Submenu::with_items(
        app,
        "Hiển thị",
        true,
        &[&PredefinedMenuItem::fullscreen(app, Some("Toàn màn hình"))?],
    )?;
    let window = Submenu::with_id_and_items(
        app,
        WINDOW_SUBMENU_ID,
        "Cửa sổ",
        true,
        &[
            &PredefinedMenuItem::minimize(app, Some("Thu nhỏ"))?,
            &PredefinedMenuItem::maximize(app, Some("Phóng to"))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::close_window(app, Some("Đóng cửa sổ"))?,
        ],
    )?;
    Menu::with_items(app, &[&app_menu, &file, &edit, &view, &window])
}

fn main() {
    tauri::Builder::default()
        .menu(vietnamese_menu)
        .manage(Grants::default())
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![rpc, choose_folder])
        .setup(|app| {
            let engine =
                sidecar::Sidecar::new(app.handle().clone()).map_err(std::io::Error::other)?;
            app.manage(engine);
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::DragDrop(tauri::DragDropEvent::Drop { paths, .. }) = event {
                let folders: Vec<_> = paths
                    .iter()
                    .filter_map(|path| grant(window.app_handle(), path.clone()).ok())
                    .collect();
                let _ = window.emit("folders_dropped", json!(folders));
            }
        })
        .build(tauri::generate_context!())
        .expect("Could not start MomentCull")
        .run(|app, event| {
            if matches!(event, tauri::RunEvent::Exit) {
                app.state::<sidecar::Sidecar>().stop();
            }
        });
}
