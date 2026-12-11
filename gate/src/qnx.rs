use std::io;

// build.rs sets pogate_qnx for every QNX target after it builds qnx_flags.o.
#[cfg(pogate_qnx)]
#[allow(unsafe_code)]
pub fn drop_abilities() -> io::Result<()> {
    use std::ffi::{c_int, c_uint};

    unsafe extern "C" {
        fn procmgr_ability(pid: c_int, ability: c_uint, ...) -> c_int;
        static pogate_deny_and_lock: c_uint;
    }

    // SAFETY: The SDK supplies the unsigned flag word with the end marker.
    // PID 0 selects this process. This flag word takes no extra arguments.
    let status = unsafe { procmgr_ability(0, pogate_deny_and_lock) };
    if status != 0 {
        return Err(io::Error::other(format!(
            "QNX procmgr_ability failed: {}",
            io::Error::from_raw_os_error(status)
        )));
    }
    super::log(format_args!("QNX procmgr_ability succeeded"));
    Ok(())
}

#[cfg(not(pogate_qnx))]
pub fn drop_abilities() -> io::Result<()> {
    super::log(format_args!("ability drop skipped on this host"));
    Ok(())
}
