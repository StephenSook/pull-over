// S0 probe 7: a 64 KiB shared-memory ring (shm_open + mmap) written by one
// process and read by another; the sequence counter lives in the ring, so a new
// writer process continues where the last one stopped.
//
//   p7_shm create          create and size the object (run first)
//   p7_shm writer N        append N records, continuing from the ring's counter
//   p7_shm reader IDLE_S   follow the ring until no new record for IDLE_S seconds
//   p7_shm head            print the ring's counter
//   p7_shm unlink          remove the object
#include "s0.h"

#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <fcntl.h>
#include <string_view>
#include <sys/mman.h>

namespace {

constexpr const char* kName = "/po_s0_ring";
constexpr std::size_t kSize = 64 * 1024;
constexpr std::size_t kSlot = 64;
constexpr std::uint64_t kMagic = 0x504f52494e473031ULL;  // "PORING01"

struct Header {
    std::atomic<std::uint64_t> magic;
    std::atomic<std::uint64_t> head;  // last sequence number published
    std::uint32_t slot_size;
    std::uint32_t nslots;
    char pad[kSlot - 24];
};
struct Slot {
    std::atomic<std::uint64_t> seq;
    std::uint64_t check;  // seq * a constant, so a torn slot is visible
    std::int32_t writer_pid;
    char pad[kSlot - 20];
};
static_assert(sizeof(Header) == kSlot);
static_assert(sizeof(Slot) == kSlot);
static_assert(std::atomic<std::uint64_t>::is_always_lock_free);
constexpr std::uint32_t kSlots = (kSize - sizeof(Header)) / sizeof(Slot);
constexpr std::uint64_t kMul = 0x9E3779B97F4A7C15ULL;

struct Ring {
    Header* h = nullptr;
    Slot* slots = nullptr;
};

bool map_ring(bool create, Ring& r) {
    const int fd = shm_open(kName, create ? (O_RDWR | O_CREAT) : O_RDWR, 0600);
    if (fd == -1) {
        if (create) s0::info("shm_open errno=%s", s0::en(errno));
        return false;
    }
    if (create && ftruncate(fd, kSize) == -1) {
        s0::info("ftruncate errno=%s", s0::en(errno));
        close(fd);
        return false;
    }
    void* p = mmap(nullptr, kSize, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (p == MAP_FAILED) {
        s0::info("mmap errno=%s", s0::en(errno));
        return false;
    }
    r.h = static_cast<Header*>(p);
    r.slots = reinterpret_cast<Slot*>(static_cast<char*>(p) + sizeof(Header));
    if (create && r.h->magic.load() != kMagic) {  // fresh object: initialise once
        r.h->slot_size = kSlot;
        r.h->nslots = kSlots;
        r.h->head.store(0);
        r.h->magic.store(kMagic, std::memory_order_release);
    }
    return true;
}

int cmd_writer(int n) {
    Ring r;
    const bool ok = map_ring(true, r);
    s0::check(ok, "p7.writer.map", "uid=%d size=%u", (int)getuid(), (unsigned)kSize);
    if (!ok) return s0::exit_code();
    const std::uint64_t start = r.h->head.load(std::memory_order_acquire);
    for (int i = 1; i <= n; ++i) {
        const std::uint64_t seq = start + i;
        Slot& s = r.slots[seq % kSlots];
        s.seq.store(0, std::memory_order_relaxed);  // mark in progress
        s.check = seq * kMul;
        s.writer_pid = (int)getpid();
        s.seq.store(seq, std::memory_order_release);
        r.h->head.store(seq, std::memory_order_release);
        usleep(1000);
    }
    s0::info("WRITER pid=%d wrote seq %llu..%llu", (int)getpid(), (unsigned long long)start + 1,
             (unsigned long long)start + n);
    return s0::exit_code();
}

int cmd_reader(int idle_s) {
    Ring r;
    for (int i = 0; i < 100 && !map_ring(false, r); ++i) usleep(100'000);
    s0::check(r.h != nullptr, "p7.reader.map", "opened=%d", r.h != nullptr);
    if (!r.h) return s0::exit_code();
    while (r.h->magic.load(std::memory_order_acquire) != kMagic) usleep(1000);
    std::uint64_t next = r.h->head.load(std::memory_order_acquire) + 1;
    const std::uint64_t first = next;
    std::uint64_t got = 0, gaps = 0, torn = 0;
    int last_writer = 0, writers_seen = 0;
    timespec last_new{};
    clock_gettime(CLOCK_MONOTONIC, &last_new);
    for (;;) {
        const std::uint64_t head = r.h->head.load(std::memory_order_acquire);
        if (head >= next) {
            if (head - next >= kSlots) {  // overrun: the writer lapped us
                gaps += head - next - kSlots + 1;
                next = head - kSlots + 1;
            }
            Slot& s = r.slots[next % kSlots];
            const std::uint64_t seq = s.seq.load(std::memory_order_acquire);
            if (seq != next || s.check != next * kMul) {
                ++torn;
            } else {
                ++got;
                if (s.writer_pid != last_writer) {
                    last_writer = s.writer_pid;
                    ++writers_seen;
                }
            }
            ++next;
            clock_gettime(CLOCK_MONOTONIC, &last_new);
            continue;
        }
        timespec now{};
        clock_gettime(CLOCK_MONOTONIC, &now);
        if (now.tv_sec - last_new.tv_sec >= idle_s) break;
        usleep(2000);
    }
    s0::info("READER pid=%d read seq %llu..%llu records=%llu gaps=%llu torn=%llu writer_processes=%d", (int)getpid(),
             (unsigned long long)first, (unsigned long long)next - 1, (unsigned long long)got,
             (unsigned long long)gaps, (unsigned long long)torn, writers_seen);
    s0::check(got > 0 && gaps == 0 && torn == 0, "p7.reader.continuous", "records=%llu gaps=%llu torn=%llu",
              (unsigned long long)got, (unsigned long long)gaps, (unsigned long long)torn);
    return s0::exit_code();
}

int cmd_head() {
    Ring r;
    if (!map_ring(false, r)) {
        s0::info("HEAD no ring errno=%s", s0::en(errno));
        return 1;
    }
    std::printf("HEAD %llu\n", (unsigned long long)r.h->head.load(std::memory_order_acquire));
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    const std::string_view cmd = argc > 1 ? argv[1] : "";
    const int n = argc > 2 ? std::atoi(argv[2]) : 0;
    if (cmd == "writer") return cmd_writer(n > 0 ? n : 100);
    if (cmd == "reader") return cmd_reader(n > 0 ? n : 3);
    if (cmd == "head") return cmd_head();
    if (cmd == "create") {
        Ring r;
        const bool ok = map_ring(true, r);
        s0::check(ok, "p7.create", "uid=%d name=%s size=%u slots=%u", (int)getuid(), kName, (unsigned)kSize,
                  (unsigned)kSlots);
        return s0::exit_code();
    }
    if (cmd == "unlink") {
        const int rc = shm_unlink(kName);
        s0::info("UNLINK rc=%d errno=%s", rc, rc ? s0::en(errno) : "0");
        return 0;
    }
    std::fprintf(stderr, "usage: p7_shm writer N | reader IDLE_S | head | unlink\n");
    return 125;
}
