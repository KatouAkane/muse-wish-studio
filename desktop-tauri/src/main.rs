#![windows_subsystem = "windows"]
use std::io::{BufRead, BufReader};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, Stdio};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = std::env::var_os("MUSEWISH_ROOT").map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(".."));
    let python = std::env::var_os("MUSEWISH_PYTHON").unwrap_or_else(|| "python".into());
    let mut host = Command::new(python);
    host.current_dir(root).args(["scripts/desktop_host.py", "--host"]);
    if std::env::args().any(|a| a == "--gpu") { host.arg("--gpu"); }
    let mut child = host.creation_flags(0x08000000)
        .stdin(Stdio::piped()).stdout(Stdio::piped()).spawn()?;
    let mut status = String::new();
    BufReader::new(child.stdout.take().unwrap()).read_line(&mut status)?;
    if status.trim() != "ready" {
        child.wait()?;
        return Err("Studio service unavailable".into());
    }
    let result = tauri::Builder::default().run(tauri::generate_context!());
    drop(child.stdin.take());
    child.wait()?;
    result?;
    Ok(())
}
