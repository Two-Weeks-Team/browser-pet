use crate::install::{atomic_write, lock, read, settings};
use fs2::FileExt;
use serde::{Deserialize, Serialize};
use std::fs::{self, File, OpenOptions};
use std::io;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::Command;

const APP_ID_REQUIREMENT: &str = "identifier \"dev.memexinbrowser.app\"";
const APP_MAIN: &str = "Contents/MacOS/MemexInBrowserApp";

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Ownership {
    format: u8,
    data: PathBuf,
}

fn private_home(home: &Path, create: bool) -> io::Result<PathBuf> {
    if !home.is_absolute() || home.parent().is_none() {
        return Err(io::Error::other("use an absolute Memex data directory"));
    }
    if create {
        fs::DirBuilder::new()
            .mode(0o700)
            .recursive(true)
            .create(home)?;
    }
    match fs::symlink_metadata(home) {
        Ok(metadata) if metadata.is_dir() && metadata.permissions().mode() & 0o077 == 0 => {
            fs::canonicalize(home)
        }
        _ => Err(io::Error::other("the Memex data directory must be private")),
    }
}

fn app_path(path: &Path) -> io::Result<PathBuf> {
    let Some(parent) = path.parent().filter(|path| path.is_absolute()) else {
        return Err(io::Error::other("use an absolute installation path"));
    };
    let name = path
        .file_name()
        .ok_or_else(|| io::Error::other("missing app name"))?;
    if path.extension().is_none_or(|extension| extension != "app") {
        return Err(io::Error::other(
            "the Mac application path must end in .app",
        ));
    }
    Ok(fs::canonicalize(parent)?.join(name))
}

fn secure_locks(home: &Path) -> io::Result<Vec<File>> {
    let mut result = Vec::new();
    for name in ["relay-start.lock", "core.lock"] {
        let path = home.join(name);
        if fs::symlink_metadata(&path).is_ok_and(|entry| !entry.is_file()) {
            return Err(io::Error::other(format!(
                "unexpected file at {}",
                path.display()
            )));
        }
        let file = OpenOptions::new()
            .create(true)
            .write(true)
            .truncate(false)
            .mode(0o600)
            .open(&path)?;
        FileExt::try_lock_exclusive(&file).map_err(|error| {
            if error.kind() == io::ErrorKind::WouldBlock {
                io::Error::other("quit Memex in Browser before changing its installation")
            } else {
                error
            }
        })?;
        result.push(file);
    }
    Ok(result)
}

fn exists_here(path: &Path) -> io::Result<bool> {
    match fs::symlink_metadata(path) {
        Ok(metadata) if metadata.is_dir() => Ok(true),
        Ok(_) => Err(io::Error::other(format!(
            "unexpected item at {}",
            path.display()
        ))),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(error) => Err(error),
    }
}

fn verify_app(app: &Path) -> io::Result<()> {
    if !exists_here(app)? || !app.join(APP_MAIN).is_file() {
        return Err(io::Error::other(format!(
            "Memex executable is missing at {}",
            app.display()
        )));
    }
    let status = Command::new("/usr/bin/codesign")
        .args(["--verify", "--strict", "--deep"])
        .arg(format!("-R={APP_ID_REQUIREMENT}"))
        .arg(app)
        .status()?;
    if !status.success() {
        return Err(io::Error::other(format!(
            "could not verify the Memex app at {}",
            app.display()
        )));
    }
    Ok(())
}

fn sidecar(app: &Path) -> PathBuf {
    let name = app
        .file_name()
        .expect("app path has a name")
        .to_string_lossy();
    app.with_file_name(format!(".{name}.memex-installation.json"))
}

fn previous(app: &Path) -> PathBuf {
    let name = app
        .file_name()
        .expect("app path has a name")
        .to_string_lossy();
    app.with_file_name(format!(".{name}.previous-memex.app"))
}

fn ownership(app: &Path, home: &Path, required: bool) -> io::Result<()> {
    match read(&sidecar(app))? {
        Some(value) => {
            let owner: Ownership = serde_json::from_str(&value).map_err(io::Error::other)?;
            if owner.format != 1 || owner.data != home {
                return Err(io::Error::other(
                    "this application belongs to another data directory",
                ));
            }
        }
        None if required => {
            return Err(io::Error::other(
                "could not find this Memex installation record",
            ));
        }
        None => {}
    }
    Ok(())
}

pub fn install_app(home: &Path, app: &Path, incoming: &Path, hosts: &[PathBuf]) -> io::Result<()> {
    let home = private_home(home, true)?;
    let app = app_path(app)?;
    let incoming = app_path(incoming)?;
    if app == incoming || app.starts_with(&home) || home.starts_with(&app) {
        return Err(io::Error::other(
            "use separate source, application and data paths",
        ));
    }

    let _data_locks = secure_locks(&home)?;
    let parent = app.parent().expect("app parent");
    let _app_lock = lock(parent)?;
    ownership(&app, &home, false)?;
    verify_app(&incoming)?;

    let backup = previous(&app);
    if exists_here(&backup)? {
        verify_app(&backup)?;
        if exists_here(&app)? {
            verify_app(&app)?;
            fs::remove_dir_all(&app)?;
        }
        fs::rename(&backup, &app)?;
    }
    if exists_here(&app)? {
        verify_app(&app)?;
        fs::rename(&app, &backup)?;
    }
    if let Err(error) = fs::rename(&incoming, &app) {
        if exists_here(&backup)? {
            fs::rename(&backup, &app)?;
        }
        return Err(error);
    }
    if let Err(error) = settings(&home, hosts, Some(&app)) {
        fs::rename(&app, &incoming)?;
        if exists_here(&backup)? {
            fs::rename(&backup, &app)?;
        }
        return Err(error);
    }
    let record = serde_json::to_string(&Ownership {
        format: 1,
        data: home,
    })
    .map_err(io::Error::other)?;
    atomic_write(&sidecar(&app), Some(&record))?;
    if exists_here(&backup)? {
        fs::remove_dir_all(backup)?;
    }
    Ok(())
}

pub fn uninstall_app(home: &Path, app: &Path) -> io::Result<()> {
    let app = app_path(app)?;
    let _app_lock = lock(app.parent().expect("app parent"))?;
    verify_app(&app)?;
    let data_exists = exists_here(home)?;
    let home = if data_exists {
        private_home(home, false)?
    } else {
        let parent = home
            .parent()
            .filter(|path| path.is_absolute())
            .ok_or_else(|| io::Error::other("missing data directory parent"))?;
        let name = home
            .file_name()
            .ok_or_else(|| io::Error::other("missing data directory name"))?;
        fs::canonicalize(parent)?.join(name)
    };
    ownership(&app, &home, true)?;
    if home == app
        || app.starts_with(&home)
        || home.starts_with(&app)
        || exists_here(&previous(&app))?
    {
        return Err(io::Error::other(
            "resolve the interrupted install before removing Memex",
        ));
    }
    let _data_locks = if data_exists {
        let locks = secure_locks(&home)?;
        settings(&home, &[], None)?;
        locks
    } else {
        Vec::new()
    };
    let status = Command::new(app.join(APP_MAIN))
        .arg("--delete-memory-key")
        .arg(&home)
        .status()?;
    if !status.success() {
        return Err(io::Error::other(
            "the Mac could not remove the Memex Keychain item",
        ));
    }
    if data_exists {
        fs::remove_dir_all(&home)?;
    }
    fs::remove_dir_all(&app)?;
    atomic_write(&sidecar(&app), None)?;
    Ok(())
}
