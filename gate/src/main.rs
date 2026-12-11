#![deny(unsafe_code)]

mod qnx;

use pogate::frame::{DropReason, Event, Parser};
use std::env;
use std::fmt;
use std::io::{self, ErrorKind, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

const USAGE: &str = "usage: pogate [--listen 127.0.0.1:7071] [--forward-port 7072]";
const COUNTER_PERIOD: Duration = Duration::from_secs(5);
const IDLE_WAIT: Duration = Duration::from_millis(2);

struct Config {
    listen: SocketAddr,
    forward_port: u16,
}

impl Config {
    fn parse(mut args: impl Iterator<Item = String>) -> Result<Option<Self>, String> {
        let mut config = Self {
            listen: (Ipv4Addr::LOCALHOST, 7071).into(),
            forward_port: 7072,
        };
        while let Some(flag) = args.next() {
            match flag.as_str() {
                "--help" | "-h" => return Ok(None),
                "--listen" => {
                    config.listen = args
                        .next()
                        .ok_or("--listen needs an IP address and port")?
                        .parse()
                        .map_err(|_| "--listen needs an IP address and port")?;
                }
                "--forward-port" => {
                    config.forward_port = args
                        .next()
                        .ok_or("--forward-port needs a port number")?
                        .parse()
                        .map_err(|_| "--forward-port needs a port number")?;
                }
                _ => return Err(format!("unknown option {flag}")),
            }
        }
        Ok(Some(config))
    }
}

fn log(message: fmt::Arguments<'_>) {
    let _ = writeln!(io::stderr().lock(), "{message}");
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum OutputDrop {
    NoConsumer,
    Backpressure,
    PartialWrite,
    ConsumerIo,
}

impl OutputDrop {
    const ALL: [Self; 4] = [
        Self::NoConsumer,
        Self::Backpressure,
        Self::PartialWrite,
        Self::ConsumerIo,
    ];

    fn label(self) -> &'static str {
        match self {
            Self::NoConsumer => "no_consumer",
            Self::Backpressure => "backpressure",
            Self::PartialWrite => "partial_write",
            Self::ConsumerIo => "consumer_io",
        }
    }
}

#[derive(Default)]
struct Counters {
    frames_ok: u64,
    gaps: u64,
    input_drops: [u64; DropReason::ALL.len()],
    output_drops: [u64; OutputDrop::ALL.len()],
}

impl Counters {
    fn input_drop(&mut self, reason: DropReason) {
        self.input_drops[reason as usize] += 1;
        log(format_args!("drop reason={}", reason.label()));
    }

    fn record(&mut self, event: Event<'_>, consumer: &mut Option<TcpStream>) {
        match event {
            Event::Drop(reason) => self.input_drop(reason),
            Event::Frame {
                sequence,
                missing,
                pcm,
            } => {
                self.frames_ok += 1;
                if missing != 0 {
                    self.gaps += 1;
                    log(format_args!("gap sequence={sequence} missing={missing}"));
                }
                if let Err(reason) = forward(consumer, pcm) {
                    self.output_drops[reason as usize] += 1;
                    log(format_args!(
                        "drop reason={} sequence={sequence}",
                        reason.label()
                    ));
                }
            }
        }
    }

    fn report(&self) -> io::Result<()> {
        let mut out = io::stderr().lock();
        write!(
            out,
            "counters frames_ok={} gaps={}",
            self.frames_ok, self.gaps
        )?;
        for (reason, count) in DropReason::ALL.into_iter().zip(self.input_drops) {
            write!(out, " {}={count}", reason.label())?;
        }
        for (reason, count) in OutputDrop::ALL.into_iter().zip(self.output_drops) {
            write!(out, " {}={count}", reason.label())?;
        }
        writeln!(out)
    }
}

fn write_pcm(writer: &mut impl Write, pcm: &[u8]) -> Result<(), OutputDrop> {
    match writer.write(pcm) {
        Ok(count) if count == pcm.len() => Ok(()),
        Ok(0) => Err(OutputDrop::ConsumerIo),
        Ok(_) => Err(OutputDrop::PartialWrite),
        Err(error) if retryable(&error) => Err(OutputDrop::Backpressure),
        Err(_) => Err(OutputDrop::ConsumerIo),
    }
}

fn forward(consumer: &mut Option<TcpStream>, pcm: &[u8]) -> Result<(), OutputDrop> {
    if pcm.is_empty() {
        return Ok(());
    }
    let Some(stream) = consumer else {
        return Err(OutputDrop::NoConsumer);
    };
    let result = write_pcm(stream, pcm);
    // Do not splice another frame onto an incomplete PCM sample.
    if matches!(
        result,
        Err(OutputDrop::PartialWrite | OutputDrop::ConsumerIo)
    ) {
        *consumer = None;
    }
    result
}

fn retryable(error: &io::Error) -> bool {
    matches!(error.kind(), ErrorKind::WouldBlock | ErrorKind::Interrupted)
}

fn accept(listener: &TcpListener) -> io::Result<Option<TcpStream>> {
    match listener.accept() {
        Ok((stream, _)) => {
            stream.set_nonblocking(true)?;
            Ok(Some(stream))
        }
        Err(error) if retryable(&error) || error.kind() == ErrorKind::ConnectionAborted => Ok(None),
        Err(error) => Err(error),
    }
}

fn refresh_consumer(listener: &TcpListener, consumer: &mut Option<TcpStream>) -> io::Result<()> {
    if let Some(stream) = consumer {
        // A consumer only reads. A byte in the reverse direction closes the connection.
        if !matches!(stream.peek(&mut [0]), Err(ref error) if retryable(error)) {
            *consumer = None;
        }
    }
    if consumer.is_none() {
        *consumer = accept(listener)?;
    }
    Ok(())
}

fn read_frames(input: &TcpListener, output: &TcpListener) -> io::Result<()> {
    let mut producer = None;
    let mut consumer = None;
    let mut parser = Parser::default();
    let mut chunk = [0; 1024];
    let mut counters = Counters::default();
    let mut last_report = Instant::now();

    loop {
        if last_report.elapsed() >= COUNTER_PERIOD {
            let _ = counters.report();
            last_report = Instant::now();
        }
        if producer.is_none() {
            producer = accept(input)?;
        }
        refresh_consumer(output, &mut consumer)?;

        if let Some(stream) = &mut producer {
            match stream.read(&mut chunk) {
                Ok(count) if count != 0 => {
                    parser.feed(&chunk[..count], |event| {
                        counters.record(event, &mut consumer)
                    });
                    continue;
                }
                Err(error) if retryable(&error) => {
                    thread::sleep(IDLE_WAIT);
                    continue;
                }
                Err(error) => log(format_args!("producer disconnected: {error}")),
                Ok(_) => {}
            }
            if let Some(reason) = parser.finish() {
                counters.input_drop(reason);
            }
            producer = None;
        }
        thread::sleep(IDLE_WAIT);
    }
}

fn run(config: Config) -> io::Result<()> {
    let input = TcpListener::bind(config.listen)?;
    let output = TcpListener::bind((Ipv4Addr::LOCALHOST, config.forward_port))?;
    input.set_nonblocking(true)?;
    output.set_nonblocking(true)?;
    qnx::drop_abilities()?;
    log(format_args!(
        "ready listen={} forward={}",
        input.local_addr()?,
        output.local_addr()?
    ));
    read_frames(&input, &output)
}

fn main() -> ExitCode {
    match Config::parse(env::args().skip(1)) {
        Ok(Some(config)) => match run(config) {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                log(format_args!("pogate: {error}"));
                ExitCode::FAILURE
            }
        },
        Ok(None) => {
            println!("{USAGE}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            log(format_args!("{error}\n{USAGE}"));
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct FixedWrite(io::Result<usize>);

    impl Write for FixedWrite {
        fn write(&mut self, _: &[u8]) -> io::Result<usize> {
            match &self.0 {
                Ok(count) => Ok(*count),
                Err(error) => Err(error.kind().into()),
            }
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    #[test]
    fn absent_consumer_drops_pcm_without_queuing() {
        assert_eq!(forward(&mut None, &[1, 2]), Err(OutputDrop::NoConsumer));
        assert_eq!(forward(&mut None, &[]), Ok(()));
    }

    #[test]
    fn one_write_reports_delivery_backpressure_or_partial() {
        let pcm = [1, 2];
        assert_eq!(write_pcm(&mut FixedWrite(Ok(2)), &pcm), Ok(()));
        assert_eq!(
            write_pcm(&mut FixedWrite(Err(ErrorKind::WouldBlock.into())), &pcm),
            Err(OutputDrop::Backpressure)
        );
        assert_eq!(
            write_pcm(&mut FixedWrite(Ok(1)), &pcm),
            Err(OutputDrop::PartialWrite)
        );
        assert_eq!(
            write_pcm(&mut FixedWrite(Err(ErrorKind::BrokenPipe.into())), &pcm),
            Err(OutputDrop::ConsumerIo)
        );
    }
}
