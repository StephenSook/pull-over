use std::env;
use std::io;
use std::path::PathBuf;
use std::process::Command;

// Rust names the QNX OS `nto` on the older targets (for example
// x86_64-pc-nto-qnx710) and `qnx` on the QNX 8.0 target x86_64-pc-qnx.
const QNX_OS_NAMES: [&str; 2] = ["nto", "qnx"];

fn main() -> io::Result<()> {
    println!("cargo:rerun-if-changed=src/qnx_flags.c");
    println!("cargo::rustc-check-cfg=cfg(pogate_qnx)");

    let os = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    let target = env::var("TARGET").unwrap_or_default();
    if !QNX_OS_NAMES.contains(&os.as_str()) {
        // A QNX triple with an OS name we do not know would quietly build the
        // host stub, which skips the ability drop. Stop the build instead.
        if target.contains("qnx") || target.contains("nto") {
            return Err(io::Error::other(format!(
                "target {target} looks like QNX but reports target_os {os:?}; update QNX_OS_NAMES"
            )));
        }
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
    println!("cargo:rustc-cfg=pogate_qnx");
    Ok(())
}
