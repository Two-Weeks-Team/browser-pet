use rusqlite::Connection;
use std::error::Error;
use std::fmt::Write as _;
use std::fs::{self, OpenOptions};
use std::io;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

pub const SCHEMA_VERSION: u32 = 7;
pub type StoreResult<T> = Result<T, Box<dyn Error + Send + Sync>>;

/// Open the M2a encrypted store with its existing raw 32-byte Keychain key.
/// New installations start with the current native schema.
pub fn open_memory(path: &Path, key: &[u8; 32]) -> StoreResult<Connection> {
    match OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)
    {
        Ok(_) => {}
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
        Err(error) => return Err(error.into()),
    }

    let mut connection = Connection::open(path)?;
    apply_key(&connection, key)?;
    let version: u32 = connection.pragma_query_value(None, "user_version", |row| row.get(0))?;
    if !matches!(version, 0 | 6 | SCHEMA_VERSION) {
        return Err(format!("unsupported memory schema version {version}").into());
    }

    connection.execute_batch(
        "PRAGMA journal_mode=WAL;
         PRAGMA foreign_keys=ON;
         PRAGMA temp_store=MEMORY;
         PRAGMA secure_delete=ON;",
    )?;
    let backup = path.with_extension("sqlite3.migration");
    let staging = path.with_extension("sqlite3.migration-copy");
    match fs::remove_file(&staging) {
        Ok(()) => {}
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(error.into()),
    }
    if version == 6 && !backup.exists() {
        let busy: i64 =
            connection.query_row("PRAGMA wal_checkpoint(TRUNCATE)", [], |row| row.get(0))?;
        if busy != 0 {
            return Err("could not checkpoint the encrypted database before migration".into());
        }
        let mut temporary = OpenOptions::new()
            .create_new(true)
            .write(true)
            .mode(0o600)
            .open(&staging)?;
        io::copy(&mut fs::File::open(path)?, &mut temporary)?;
        temporary.sync_all()?;
        fs::rename(&staging, &backup)?;
    }
    if version < SCHEMA_VERSION {
        let migration = connection.transaction()?;
        if version == 0 {
            migration.execute_batch(include_str!("schema_v6.sql"))?;
        }
        migration.execute_batch(include_str!("schema_v7.sql"))?;
        migration.pragma_update(None, "user_version", SCHEMA_VERSION)?;
        migration.commit()?;
    }
    if backup.exists() {
        let mut statement = connection.prepare("PRAGMA quick_check")?;
        let results = statement
            .query_map([], |row| row.get::<_, String>(0))?
            .collect::<rusqlite::Result<Vec<_>>>()?;
        if results != ["ok"] {
            return Err("post-migration memory integrity check failed".into());
        }
        fs::remove_file(backup)?;
    }
    Ok(connection)
}

pub mod store;

pub mod wire;

pub mod embedding;

fn apply_key(connection: &Connection, key: &[u8; 32]) -> rusqlite::Result<()> {
    let encoded = key
        .iter()
        .fold(String::with_capacity(64), |mut output, byte| {
            write!(output, "{byte:02x}").expect("writing to a String cannot fail");
            output
        });
    connection.execute_batch(&format!("PRAGMA key = \"x'{encoded}'\";"))?;
    Ok(())
}

pub mod capture;

pub mod feed;

pub mod topics;

pub mod wiki;

pub mod soul;

pub mod speech;
