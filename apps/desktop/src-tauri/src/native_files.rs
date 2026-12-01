use objc2_foundation::{NSFileManager, NSURL};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    fs,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

#[derive(Debug, Deserialize)]
struct Identity {
    device: String,
    inode: String,
    size: u64,
    mtime: i64,
}

#[derive(Deserialize)]
struct Entry {
    entry: String,
    path: PathBuf,
    root: PathBuf,
    identity: Identity,
}

#[derive(Deserialize)]
struct TrashPlan {
    operation: String,
    session: String,
    entries: Vec<Entry>,
}

#[derive(Deserialize)]
struct RestorePlan {
    operation: String,
    entry: String,
    path: PathBuf,
    dst: PathBuf,
    root: PathBuf,
    identity: Identity,
}

fn canonical(path: &Path) -> Result<(), String> {
    if !path.is_absolute() || path.canonicalize().map_err(|e| e.to_string())? != path {
        return Err("Path is outside the authorized folder or contains a symlink".into());
    }
    Ok(())
}

fn check_identity(path: &Path, wanted: &Identity) -> Result<(), String> {
    canonical(path)?;
    let actual = fs::symlink_metadata(path).map_err(|e| e.to_string())?;
    let micros = actual.mtime().saturating_mul(1_000_000) + actual.mtime_nsec() / 1000;
    if !actual.file_type().is_file()
        || actual.dev().to_string() != wanted.device
        || actual.ino().to_string() != wanted.inode
        || actual.size() != wanted.size
        || micros != wanted.mtime
    {
        return Err("File identity changed since it was authorized".into());
    }
    Ok(())
}

fn preflight(entry: &Entry) -> Result<(), String> {
    canonical(&entry.root)?;
    if entry.path == entry.root || !entry.path.starts_with(&entry.root) {
        return Err("File is outside the authorized session folder".into());
    }
    check_identity(&entry.path, &entry.identity)
}

fn move_to_trash(entry: &Entry) -> Result<Option<PathBuf>, String> {
    preflight(entry)?;
    let url =
        NSURL::from_file_path(&entry.path).ok_or("Cannot represent photo path as a file URL")?;
    let mut actual = None;
    NSFileManager::defaultManager()
        .trashItemAtURL_resultingItemURL_error(&url, Some(&mut actual))
        .map_err(|e| e.localizedDescription().to_string())?;
    Ok(actual.and_then(|location| location.to_file_path()))
}

fn restore_file(plan: &RestorePlan) -> Result<(), String> {
    canonical(&plan.root)?;
    canonical(
        plan.dst
            .parent()
            .ok_or("Restore destination has no parent")?,
    )?;
    if plan.dst == plan.root || !plan.dst.starts_with(&plan.root) {
        return Err("Restore destination is outside the authorized session folder".into());
    }
    match fs::symlink_metadata(&plan.dst) {
        Ok(_) => return Err("Destination exists. Choose another filename.".into()),
        Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(e.to_string()),
        Err(_) => {}
    }
    check_identity(&plan.path, &plan.identity)?;
    let source = NSURL::from_file_path(&plan.path).ok_or("Invalid recorded Trash URL")?;
    let target = NSURL::from_file_path(&plan.dst).ok_or("Invalid restore destination URL")?;
    NSFileManager::defaultManager()
        .moveItemAtURL_toURL_error(&source, &target)
        .map_err(|e| e.localizedDescription().to_string())
}

pub fn confirm(sidecar: &crate::sidecar::Sidecar, args: Value) -> Result<Value, String> {
    let plan: TrashPlan = serde_json::from_value(sidecar.call("trash_take", args)?)
        .map_err(|e| format!("Invalid journal plan: {e}"))?;
    let mut results = Vec::with_capacity(plan.entries.len());
    let preflight_failure = plan.entries.iter().find_map(|entry| preflight(entry).err());
    for entry in plan.entries {
        let outcome = match &preflight_failure {
            Some(error) => Err(error.clone()),
            None => move_to_trash(&entry),
        };
        let mut result = json!({"operation":plan.operation,"entry":entry.entry,"success":false});
        match outcome {
            Ok(Some(path)) => {
                result["success"] = json!(true);
                result["trash_path"] = json!(path);
            }
            Ok(None) => {
                result["success"] = json!(true);
                result["error"] =
                    json!("Moved to Trash. macOS did not return a recoverable location.");
            }
            Err(error) => result["error"] = json!(error),
        }
        if let Err(error) = sidecar
            .call("trash_complete", result.clone())
            .map(|receipt| results.push(receipt))
        {
            return Err(format!("File action was interrupted after a filesystem attempt. See the Trash journal. {error}"));
        }
    }
    sidecar.call(
        "trash_finalize",
        json!({"sid":plan.session,"operation":plan.operation}),
    )?;
    Ok(Value::Array(results))
}

pub fn restore(sidecar: &crate::sidecar::Sidecar, args: Value) -> Result<Value, String> {
    let plan: RestorePlan =
        serde_json::from_value(sidecar.call("trash_restore", args)?).map_err(|e| e.to_string())?;
    let result = match restore_file(&plan) {
        Ok(()) => {
            json!({"operation":plan.operation,"entry":plan.entry,"success":true,"restored_path":plan.dst})
        }
        Err(error) => {
            json!({"operation":plan.operation,"entry":plan.entry,"success":false,"error":error})
        }
    };
    sidecar.call("restore_complete", result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_trash_round_trip_for_temporary_fixture() {
        let root =
            std::env::temp_dir().join(format!("momentcull-roundtrip-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let root = root.canonicalize().unwrap();
        let original = root.join(format!(
            "momentcull-native-fixture-{}.jpg",
            std::process::id()
        ));
        fs::write(&original, b"temporary native fixture").unwrap();
        let metadata = fs::metadata(&original).unwrap();
        let identity = Identity {
            device: metadata.dev().to_string(),
            inode: metadata.ino().to_string(),
            size: metadata.size(),
            mtime: metadata.mtime() * 1_000_000 + metadata.mtime_nsec() / 1000,
        };
        let entry = Entry {
            entry: "temporary-test".into(),
            path: original.clone(),
            root: root.clone(),
            identity,
        };
        let location = move_to_trash(&entry)
            .unwrap()
            .expect("native recoverable Trash URL");
        assert!(!original.exists());
        fs::write(&original, b"collision").unwrap();
        let mut plan = RestorePlan {
            operation: String::new(),
            entry: entry.entry,
            path: location,
            dst: original.clone(),
            root: root.clone(),
            identity: entry.identity,
        };
        assert!(restore_file(&plan).is_err());
        assert_eq!(fs::read(&original).unwrap(), b"collision");
        plan.dst = root.join("restored.jpg");
        restore_file(&plan).unwrap();
        assert_eq!(fs::read(&plan.dst).unwrap(), b"temporary native fixture");
        fs::remove_dir_all(root).unwrap();
    }
    #[test]
    fn rejects_symlink_and_refuses_to_overwrite() {
        let root = std::env::temp_dir().join(format!("momentcull-rust-{}", std::process::id()));
        fs::create_dir_all(&root).unwrap();
        let root = root.canonicalize().unwrap();
        let original = root.join("source.jpg");
        let target = root.join("target.jpg");
        fs::write(&original, b"source fixture").unwrap();
        fs::write(&target, b"existing fixture").unwrap();
        let metadata = fs::metadata(&original).unwrap();
        let identity = Identity {
            device: metadata.dev().to_string(),
            inode: metadata.ino().to_string(),
            size: metadata.size(),
            mtime: metadata.mtime() * 1_000_000 + metadata.mtime_nsec() / 1000,
        };
        let symlink = root.join("link.jpg");
        std::os::unix::fs::symlink(&original, &symlink).unwrap();
        assert!(check_identity(&symlink, &identity).is_err());
        let plan = RestorePlan {
            operation: String::new(),
            entry: String::new(),
            path: original,
            dst: target.clone(),
            root: root.clone(),
            identity,
        };
        assert!(restore_file(&plan).is_err());
        assert_eq!(fs::read(&target).unwrap(), b"existing fixture");
        fs::remove_dir_all(root).unwrap();
    }
}
