#![deny(unsafe_code)]

mod qnx;

use pogate::frame::{DropReason, Event, Parser};
use std::env;
use std::fmt;
use std::io::{self, ErrorKind, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream, ToSocketAddrs};
use std::process::ExitCode;
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const USAGE: &str = "usage: pogate [--listen IP:PORT | --connect HOST:PORT] [--forward-port 7072]";
const COUNTER_PERIOD: Duration = Duration::from_secs(5);
const IDLE_WAIT: Duration = Duration::from_millis(2);
const INITIAL_BACKOFF: Duration = Duration::from_millis(100);
const MAX_BACKOFF: Duration = Duration::from_secs(2);
const CONNECT_TIMEOUT: Duration = Duration::from_secs(2);

#[derive(Debug, PartialEq, Eq)]
enum InputMode {
    Listen(SocketAddr),
    Connect(String),
}

struct Config {
    input: InputMode,
    forward_port: u16,
}

impl Config {
    fn parse(mut args: impl Iterator<Item = String>) -> Result<Option<Self>, String> {
        let mut input = None;
        let mut forward_port = 7072;
        while let Some(flag) = args.next() {
            match flag.as_str() {
                "--help" | "-h" => return Ok(None),
                "--listen" | "--connect" => {
                    if input.is_some() {
                        return Err("specify only one --listen or --connect option".into());
                    }
                    input = Some(if flag == "--listen" {
                        let message = "--listen needs an IP address and port";
                        InputMode::Listen(args.next().ok_or(message)?.parse().map_err(|_| message)?)
                    } else {
                        let message = "--connect needs a host and port";
                        let address = args.next().ok_or(message)?;
                        let (host, port) = address.rsplit_once(':').ok_or(message)?;
                        if host.is_empty() || host.starts_with('-') || port.parse::<u16>().is_err()
                        {
                            return Err(message.into());
                        }
                        InputMode::Connect(address)
                    });
                }
                "--forward-port" => {
                    forward_port = args
                        .next()
                        .ok_or("--forward-port needs a port number")?
                        .parse()
                        .map_err(|_| "--forward-port needs a port number")?;
                }
                _ => return Err(format!("unknown option {flag}")),
            }
        }
        Ok(Some(Self {
            input: input.unwrap_or(InputMode::Listen((Ipv4Addr::LOCALHOST, 7071).into())),
            forward_port,
        }))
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
    reconnects: u64,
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
            "counters frames_ok={} gaps={} reconnects={}",
            self.frames_ok, self.gaps, self.reconnects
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

enum Input {
    Listen(TcpListener),
    Connect(Dialer),
}

struct Dialer {
    address: String,
    attempt: Option<JoinHandle<io::Result<TcpStream>>>,
    next_attempt: Instant,
    backoff: Duration,
}

fn next_backoff(delay: Duration) -> Duration {
    (delay * 2).min(MAX_BACKOFF)
}

fn dial(address: &str) -> io::Result<TcpStream> {
    let mut last_error =
        io::Error::new(ErrorKind::AddrNotAvailable, "host has no socket addresses");
    for address in address.to_socket_addrs()? {
        match TcpStream::connect_timeout(&address, CONNECT_TIMEOUT) {
            Ok(stream) => {
                stream.set_nonblocking(true)?;
                return Ok(stream);
            }
            Err(error) => last_error = error,
        }
    }
    Err(last_error)
}

impl Dialer {
    fn new(address: String) -> Self {
        Self {
            address,
            attempt: None,
            next_attempt: Instant::now(),
            backoff: INITIAL_BACKOFF,
        }
    }

    fn retry(&mut self, counters: &mut Counters) {
        counters.reconnects += 1;
        self.next_attempt = Instant::now() + self.backoff;
        self.backoff = next_backoff(self.backoff);
    }

    fn poll(&mut self, counters: &mut Counters) -> Option<TcpStream> {
        let result = if self.attempt.as_ref().is_some_and(JoinHandle::is_finished) {
            self.attempt
                .take()?
                .join()
                .unwrap_or_else(|_| Err(io::Error::other("dial worker stopped unexpectedly")))
        } else if self.attempt.is_none() && Instant::now() >= self.next_attempt {
            // DNS and TCP setup can wait. Keep one attempt off the PCM loop.
            let address = self.address.clone();
            match thread::Builder::new().spawn(move || dial(&address)) {
                Ok(attempt) => {
                    self.attempt = Some(attempt);
                    return None;
                }
                Err(error) => Err(error),
            }
        } else {
            return None;
        };

        match result {
            Ok(stream) => {
                self.backoff = INITIAL_BACKOFF;
                Some(stream)
            }
            Err(error) => {
                log(format_args!("connect failed: {error}"));
                self.retry(counters);
                None
            }
        }
    }
}

fn read_frames(mut input: Input, output: &TcpListener) -> io::Result<()> {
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
            producer = match &mut input {
                Input::Listen(listener) => accept(listener)?,
                Input::Connect(dialer) => dialer.poll(&mut counters),
            };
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
            // Account for any tail and reset sequence state before the next connection.
            if let Some(reason) = parser.finish() {
                counters.input_drop(reason);
            }
            producer = None;
            if let Input::Connect(dialer) = &mut input {
                dialer.retry(&mut counters);
            }
        }
        thread::sleep(IDLE_WAIT);
    }
}

fn run(config: Config) -> io::Result<()> {
    let (input, ready) = match config.input {
        InputMode::Listen(address) => {
            let listener = TcpListener::bind(address)?;
            listener.set_nonblocking(true)?;
            let ready = format!("listen={}", listener.local_addr()?);
            (Input::Listen(listener), ready)
        }
        InputMode::Connect(address) => {
            let ready = format!("connect={address}");
            (Input::Connect(Dialer::new(address)), ready)
        }
    };
    let output = TcpListener::bind((Ipv4Addr::LOCALHOST, config.forward_port))?;
    output.set_nonblocking(true)?;
    qnx::drop_abilities()?;
    log(format_args!(
        "ready {ready} forward={}",
        output.local_addr()?
    ));
    read_frames(input, &output)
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

    #[test]
    fn input_modes_are_exclusive_and_default_to_listen() {
        let parse = |args: &[&str]| Config::parse(args.iter().map(|arg| (*arg).to_owned()));
        let default = parse(&[]).unwrap().unwrap();
        assert_eq!(
            default.input,
            InputMode::Listen((Ipv4Addr::LOCALHOST, 7071).into())
        );
        assert_eq!(default.forward_port, 7072);

        let listen = parse(&["--listen", "127.0.0.1:9000"]).unwrap().unwrap();
        assert_eq!(
            listen.input,
            InputMode::Listen((Ipv4Addr::LOCALHOST, 9000).into())
        );

        let connect = parse(&["--connect", "host.example:7071", "--forward-port", "9001"])
            .unwrap()
            .unwrap();
        assert_eq!(
            connect.input,
            InputMode::Connect("host.example:7071".into())
        );
        assert_eq!(connect.forward_port, 9001);

        assert!(
            parse(&[
                "--listen",
                "127.0.0.1:9000",
                "--connect",
                "host.example:7071"
            ])
            .is_err()
        );
        assert!(
            parse(&[
                "--connect",
                "host.example:7071",
                "--listen",
                "127.0.0.1:9000"
            ])
            .is_err()
        );
        assert!(parse(&["--connect", "host.example"]).is_err());
    }

    #[test]
    fn retry_delay_doubles_and_stays_at_two_seconds() {
        let mut delay = INITIAL_BACKOFF;
        for expected_ms in [100, 200, 400, 800, 1600, 2000, 2000] {
            assert_eq!(delay, Duration::from_millis(expected_ms));
            delay = next_backoff(delay);
        }
    }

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
