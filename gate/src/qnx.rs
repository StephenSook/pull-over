use std::io;

// build.rs sets pogate_qnx for every QNX target after it builds qnx_flags.o.
#[cfg(pogate_qnx)]
#[allow(unsafe_code)]
pub fn drop_abilities() -> io::Result<()> {
    use std::ffi::c_int;

    unsafe extern "C" {
        // gate/src/qnx_flags.c: deny and lock every ability except io-sock's
        // network/jailroot, kept for nonroot so the gate can open its socket.
        fn pogate_drop_abilities() -> c_int;
    }

    // SAFETY: A C function with no arguments that only calls procmgr_ability_lookup and
    // procmgr_ability for this process; it returns 0 or an errno value.
    let status = unsafe { pogate_drop_abilities() };
    if status != 0 {
        return Err(io::Error::other(format!(
            "QNX ability drop failed: {}",
            io::Error::from_raw_os_error(status)
        )));
    }
    super::log(format_args!(
        "QNX ability drop succeeded (all denied and locked; network/jailroot kept for nonroot)"
    ));
    Ok(())
}

#[cfg(not(pogate_qnx))]
pub fn drop_abilities() -> io::Result<()> {
    super::log(format_args!("ability drop skipped on this host"));
    Ok(())
}
