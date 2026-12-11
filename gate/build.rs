use std::env;
use std::io;
use std::path::PathBuf;
use std::process::Command;

fn main() -> io::Result<()> {
    println!("cargo:rerun-if-changed=src/qnx_flags.c");
    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("nto") {
        return Ok(());
    }
    println!("cargo:rerun-if-env-changed=QNX_HOST");
    println!("cargo:rerun-if-env-changed=QNX_TARGET");

    if env::var("CARGO_CFG_TARGET_ARCH").as_deref() != Ok("x86_64") {
        return Err(io::Error::other("pogate targets QNX x86_64"));
    }
    let out_dir = env::var_os("OUT_DIR").ok_or_else(|| io::Error::other("missing OUT_DIR"))?;
    let object = PathBuf::from(out_dir).join("qnx_flags.o");
    let status = Command::new("qcc")
        .args([
            "-Vgcc_ntox86_64",
            "-D_QNX_SOURCE",
            "-fPIC",
            "-c",
            "src/qnx_flags.c",
            "-o",
        ])
        .arg(&object)
        .status()?;
    if !status.success() {
        return Err(io::Error::other(format!("QNX flag build failed: {status}")));
    }
    println!("cargo:rustc-link-arg-bin=pogate={}", object.display());
    Ok(())
}
