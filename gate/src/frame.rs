const MAGIC: &[u8; 4] = b"POGT";
const HEADER_LEN: usize = 24;
const MAX_PAYLOAD: usize = 4096;
const MAX_FRAME: usize = HEADER_LEN + MAX_PAYLOAD;
const CRC_OFFSET: usize = 20;
const SAMPLE_RATE: u32 = 16_000;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DropReason {
    Magic,
    Version,
    Source,
    Flags,
    Rate,
    Length,
    Crc,
    Sequence,
    Truncated,
}

impl DropReason {
    pub const ALL: [Self; 9] = [
        Self::Magic,
        Self::Version,
        Self::Source,
        Self::Flags,
        Self::Rate,
        Self::Length,
        Self::Crc,
        Self::Sequence,
        Self::Truncated,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Self::Magic => "bad_magic",
            Self::Version => "bad_version",
            Self::Source => "bad_source",
            Self::Flags => "bad_flags",
            Self::Rate => "bad_rate",
            Self::Length => "bad_length",
            Self::Crc => "bad_crc",
            Self::Sequence => "bad_sequence",
            Self::Truncated => "truncated",
        }
    }
}

#[derive(Debug, Eq, PartialEq)]
pub enum Event<'a> {
    Frame {
        sequence: u32,
        missing: u32,
        pcm: &'a [u8],
    },
    Drop(DropReason),
}

pub struct Parser {
    bytes: [u8; MAX_FRAME],
    len: usize,
    needed: usize,
    recovering: bool,
    last_sequence: Option<u32>,
}

impl Default for Parser {
    fn default() -> Self {
        Self {
            bytes: [0; MAX_FRAME],
            len: 0,
            needed: MAGIC.len(),
            recovering: false,
            last_sequence: None,
        }
    }
}

impl Parser {
    pub fn feed(&mut self, mut chunk: &[u8], mut emit: impl FnMut(Event<'_>)) {
        while !chunk.is_empty() {
            let take = chunk.len().min(self.needed - self.len);
            let end = self.len + take;
            self.bytes[self.len..end].copy_from_slice(&chunk[..take]);
            self.len = end;
            chunk = &chunk[take..];
            self.parse_ready(&mut emit);
        }
    }

    pub fn finish(&mut self) -> Option<DropReason> {
        let remaining = &self.bytes[..self.len];
        let reason = if remaining.is_empty() {
            None
        } else if MAGIC.starts_with(remaining) || remaining.starts_with(MAGIC) {
            Some(DropReason::Truncated)
        } else if self.recovering {
            None
        } else {
            Some(DropReason::Magic)
        };
        self.len = 0;
        self.needed = MAGIC.len();
        self.recovering = false;
        self.last_sequence = None;
        reason
    }

    fn parse_ready(&mut self, emit: &mut impl FnMut(Event<'_>)) {
        while self.len >= self.needed {
            if self.needed == MAGIC.len() {
                if self.bytes.starts_with(MAGIC) {
                    self.recovering = false;
                    self.needed = HEADER_LEN;
                } else {
                    if !self.recovering {
                        emit(Event::Drop(DropReason::Magic));
                        self.recovering = true;
                    }
                    self.seek_magic(1);
                }
                continue;
            }

            if self.needed == HEADER_LEN {
                match self.frame_length() {
                    Ok(length) => self.needed = length,
                    Err(reason) => {
                        emit(Event::Drop(reason));
                        self.recovering = true;
                        self.seek_magic(1);
                        continue;
                    }
                }
            }

            if self.len < self.needed {
                break;
            }

            let frame = &self.bytes[..self.needed];
            if frame_crc(frame) != read_u32(frame, CRC_OFFSET) {
                emit(Event::Drop(DropReason::Crc));
                // A damaged length can put the next frame inside this candidate.
                self.seek_magic(1);
                continue;
            }

            let sequence = read_u32(frame, 8);
            let advance = self
                .last_sequence
                .map_or(1, |last| sequence.wrapping_sub(last));
            if (1..=0x7fff_ffff).contains(&advance) {
                self.last_sequence = Some(sequence);
                emit(Event::Frame {
                    sequence,
                    missing: advance - 1,
                    pcm: &frame[HEADER_LEN..],
                });
            } else {
                emit(Event::Drop(DropReason::Sequence));
            }
            self.discard_prefix(self.needed);
        }
    }

    fn frame_length(&self) -> Result<usize, DropReason> {
        if self.bytes[4] != 1 {
            return Err(DropReason::Version);
        }
        if !matches!(self.bytes[5], 1 | 2) {
            return Err(DropReason::Source);
        }
        if self.bytes[6..8] != [0, 0] {
            return Err(DropReason::Flags);
        }
        if read_u32(&self.bytes, 12) != SAMPLE_RATE {
            return Err(DropReason::Rate);
        }
        let length = read_u32(&self.bytes, 16) as usize;
        if length > MAX_PAYLOAD || !length.is_multiple_of(2) {
            return Err(DropReason::Length);
        }
        Ok(HEADER_LEN + length)
    }

    fn seek_magic(&mut self, start: usize) {
        let bytes = &self.bytes[start..self.len];
        let next = bytes
            .windows(MAGIC.len())
            .position(|window| window == MAGIC);
        let keep = (1..MAGIC.len())
            .rev()
            .find(|&size| bytes.ends_with(&MAGIC[..size]))
            .unwrap_or(0);
        self.discard_prefix(next.map_or(self.len - keep, |offset| start + offset));
    }

    fn discard_prefix(&mut self, count: usize) {
        self.bytes.copy_within(count..self.len, 0);
        self.len -= count;
        self.needed = MAGIC.len();
    }
}

fn read_u32(bytes: &[u8], at: usize) -> u32 {
    u32::from_le_bytes([bytes[at], bytes[at + 1], bytes[at + 2], bytes[at + 3]])
}

const CRC_TABLE: [u32; 256] = {
    let mut table = [0; 256];
    let mut index = 0;
    while index < table.len() {
        let mut entry = index as u32;
        let mut bit = 0;
        while bit < 8 {
            entry = if entry & 1 != 0 {
                (entry >> 1) ^ 0xedb8_8320
            } else {
                entry >> 1
            };
            bit += 1;
        }
        table[index] = entry;
        index += 1;
    }
    table
};

fn crc32(bytes: impl IntoIterator<Item = u8>) -> u32 {
    let mut crc = u32::MAX;
    for byte in bytes {
        let index = (crc as u8 ^ byte) as usize;
        crc = (crc >> 8) ^ CRC_TABLE[index];
    }
    !crc
}

fn frame_crc(frame: &[u8]) -> u32 {
    crc32(
        frame[..CRC_OFFSET]
            .iter()
            .copied()
            .chain([0; 4])
            .chain(frame[HEADER_LEN..].iter().copied()),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Debug, Eq, PartialEq)]
    enum Seen {
        Frame(u32, u32, Vec<u8>),
        Drop(DropReason),
    }

    fn seen(event: Event<'_>) -> Seen {
        match event {
            Event::Frame {
                sequence,
                missing,
                pcm,
            } => Seen::Frame(sequence, missing, pcm.to_vec()),
            Event::Drop(reason) => Seen::Drop(reason),
        }
    }

    fn frame(sequence: u32, pcm: &[u8]) -> Vec<u8> {
        let mut bytes = Vec::from(*MAGIC);
        bytes.extend_from_slice(&[1, 1, 0, 0]);
        bytes.extend_from_slice(&sequence.to_le_bytes());
        bytes.extend_from_slice(&SAMPLE_RATE.to_le_bytes());
        bytes.extend_from_slice(&(pcm.len() as u32).to_le_bytes());
        bytes.extend_from_slice(&[0; 4]);
        bytes.extend_from_slice(pcm);
        fix_crc(&mut bytes);
        bytes
    }

    fn fix_crc(bytes: &mut [u8]) {
        let crc = frame_crc(bytes);
        bytes[CRC_OFFSET..HEADER_LEN].copy_from_slice(&crc.to_le_bytes());
    }

    fn parse(chunks: impl IntoIterator<Item = impl AsRef<[u8]>>) -> Vec<Seen> {
        let mut parser = Parser::default();
        let mut events = Vec::new();
        for chunk in chunks {
            parser.feed(chunk.as_ref(), |event| events.push(seen(event)));
        }
        if let Some(reason) = parser.finish() {
            events.push(Seen::Drop(reason));
        }
        events
    }

    #[test]
    fn crc32_matches_ieee_check_value() {
        assert_eq!(crc32(*b"123456789"), 0xcbf4_3926);
    }

    #[test]
    fn parses_python_sender_golden_frames() {
        let fixtures = [
            include_str!("../../tests/data/gate/valid.hex"),
            include_str!("../../tests/data/gate/bad_crc.hex"),
            include_str!("../../tests/data/gate/gap.hex"),
        ];
        let bytes = fixtures.map(|fixture| {
            let hex = fixture.trim();
            assert_eq!(hex.len() % 2, 0);
            (0..hex.len())
                .step_by(2)
                .map(|i| u8::from_str_radix(&hex[i..i + 2], 16).expect("fixture is hex"))
                .collect::<Vec<_>>()
        });
        assert_eq!(
            parse(bytes),
            [
                Seen::Frame(0, 0, vec![1, 0, 255, 255]),
                Seen::Drop(DropReason::Crc),
                Seen::Frame(3, 2, vec![3, 0, 253, 255])
            ]
        );
    }

    #[test]
    fn bad_magic() {
        let mut bytes = frame(0, &[1, 2]);
        bytes[0] = b'X';
        assert_eq!(parse([bytes]), [Seen::Drop(DropReason::Magic)]);
    }

    fn rejects_header(at: usize, value: &[u8], reason: DropReason) {
        let mut bytes = frame(0, &[1, 2]);
        bytes[at..at + value.len()].copy_from_slice(value);
        fix_crc(&mut bytes);
        bytes.extend(frame(1, &[3, 4]));
        assert_eq!(
            parse([bytes]),
            [Seen::Drop(reason), Seen::Frame(1, 0, vec![3, 4])]
        );
    }

    #[test]
    fn bad_version() {
        rejects_header(4, &[2], DropReason::Version);
    }

    #[test]
    fn bad_source() {
        rejects_header(5, &[0], DropReason::Source);
    }

    #[test]
    fn bad_flags() {
        rejects_header(6, &[0, 1], DropReason::Flags);
    }

    #[test]
    fn bad_rate() {
        rejects_header(12, &8_000u32.to_le_bytes(), DropReason::Rate);
    }

    #[test]
    fn odd_length() {
        rejects_header(16, &3u32.to_le_bytes(), DropReason::Length);
    }

    #[test]
    fn oversized_length() {
        rejects_header(16, &4_098u32.to_le_bytes(), DropReason::Length);
    }

    #[test]
    fn bad_crc_preserves_last_accepted_sequence() {
        let mut bad = frame(1, &[3, 4]);
        bad[HEADER_LEN] ^= 1;
        assert_eq!(
            parse([frame(0, &[1, 2]), bad, frame(2, &[5, 6])]),
            [
                Seen::Frame(0, 0, vec![1, 2]),
                Seen::Drop(DropReason::Crc),
                Seen::Frame(2, 1, vec![5, 6])
            ]
        );
    }

    #[test]
    fn plausible_damaged_length_resyncs_inside_failed_candidate() {
        let mut bytes = frame(0, &[1, 2]);
        bytes[16..20].copy_from_slice(&24u32.to_le_bytes());
        bytes.extend(frame(1, &[3, 4]));
        assert_eq!(
            parse([bytes]),
            [Seen::Drop(DropReason::Crc), Seen::Frame(1, 0, vec![3, 4])]
        );
    }

    #[test]
    fn gap_repeat_and_old_sequence() {
        let sequences = [4, 7, 7, 6, 7 + 0x8000_0000, 8];
        assert_eq!(
            parse(sequences.map(|seq| frame(seq, &[]))),
            [
                Seen::Frame(4, 0, vec![]),
                Seen::Frame(7, 2, vec![]),
                Seen::Drop(DropReason::Sequence),
                Seen::Drop(DropReason::Sequence),
                Seen::Drop(DropReason::Sequence),
                Seen::Frame(8, 0, vec![])
            ]
        );
    }

    #[test]
    fn wrap_and_replay_source() {
        let mut replay = frame(0, &[1, 2]);
        replay[5] = 2;
        fix_crc(&mut replay);
        assert_eq!(
            parse([frame(u32::MAX, &[]), replay]),
            [
                Seen::Frame(u32::MAX, 0, vec![]),
                Seen::Frame(0, 0, vec![1, 2])
            ]
        );
    }

    #[test]
    fn split_at_every_byte_and_merge() {
        let pcm = vec![0x42; MAX_PAYLOAD];
        let mut merged = frame(0, &pcm);
        merged.extend(frame(1, MAGIC));
        let expected = [Seen::Frame(0, 0, pcm), Seen::Frame(1, 0, MAGIC.to_vec())];
        for split in 0..=merged.len() {
            let (first, second) = merged.split_at(split);
            assert_eq!(parse([first, second]), expected);
        }
        assert_eq!(parse(merged.chunks(1)), expected);
    }

    #[test]
    fn resync_after_garbage_and_overlapping_magic_prefix() {
        let mut bytes = b"bad POGPOGTgarbage".to_vec();
        bytes.extend(frame(9, &[1, 2]));
        let mut expected = vec![
            Seen::Drop(DropReason::Magic),
            Seen::Drop(DropReason::Version),
            Seen::Frame(9, 0, vec![1, 2]),
        ];
        // At least a full header is available after the first POGT.
        assert_eq!(parse(bytes.chunks(1)), expected);
        let mut bytes = b"bad POG".to_vec();
        bytes.extend(frame(9, &[1, 2]));
        expected.remove(1);
        assert_eq!(parse(bytes.chunks(2)), expected);
    }

    #[test]
    fn eof_counts_partial_frames() {
        let bytes = frame(0, &[1, 2]);
        for size in 1..bytes.len() {
            assert_eq!(parse([&bytes[..size]]), [Seen::Drop(DropReason::Truncated)]);
        }
        assert_eq!(parse([b"x"]), [Seen::Drop(DropReason::Magic)]);
    }

    #[test]
    fn seeded_noise_never_accepts() {
        let mut state = 0xe0ba_6315u32;
        for _ in 0..128 {
            let mut bytes = [0; MAX_FRAME * 2];
            for byte in &mut bytes {
                state ^= state << 13;
                state ^= state >> 17;
                state ^= state << 5;
                *byte = state as u8;
            }
            // Exercise header parsing as well as scanning pure noise.
            bytes[100..104].copy_from_slice(MAGIC);
            let mut parser = Parser::default();
            for chunk in bytes.chunks(1 + (state as usize % 97)) {
                parser.feed(chunk, |event| assert!(matches!(event, Event::Drop(_))));
            }
        }
    }
}
