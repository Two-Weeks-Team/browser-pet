use rusqlite::Connection;
use std::error::Error;
use std::fmt::Write as _;
use std::fs::OpenOptions;
use std::io;
use std::os::unix::fs::OpenOptionsExt;
use std::path::Path;

pub const SCHEMA_VERSION: u32 = 6;
pub type StoreResult<T> = Result<T, Box<dyn Error + Send + Sync>>;

/// Open the M2a encrypted store with its existing raw 32-byte Keychain key.
/// A fresh installation starts with the same schema so both runtimes can read it.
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
    if version != 0 && version != SCHEMA_VERSION {
        return Err(format!("unsupported memory schema version {version}").into());
    }

    connection.execute_batch(
        "PRAGMA journal_mode=WAL;
         PRAGMA foreign_keys=ON;
         PRAGMA temp_store=MEMORY;
         PRAGMA secure_delete=ON;",
    )?;
    if version == 0 {
        let migration = connection.transaction()?;
        migration.execute_batch(include_str!("schema_v6.sql"))?;
        migration.pragma_update(None, "user_version", SCHEMA_VERSION)?;
        migration.commit()?;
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
