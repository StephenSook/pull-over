#include "qnx/qnx.hpp"

#include <cerrno>
#include <fcntl.h>
#include <new>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

namespace po::qnx {

proto::Ring* create_ring(const char* name, int& err) noexcept {
  // Reopen without truncating: after a restart the writer continues the old sequence, so a
  // reader never sees the sequence go backwards.
  const int fd = shm_open(name, O_RDWR | O_CREAT, 0644);
  if (fd == -1) {
    err = errno;
    return nullptr;
  }
  struct stat st {};
  const bool fresh = fstat(fd, &st) == 0 && st.st_size < static_cast<off_t>(sizeof(proto::Ring));
  if (fresh && ftruncate(fd, sizeof(proto::Ring)) == -1) {
    err = errno;
    close(fd);
    return nullptr;
  }
  void* p = mmap(nullptr, sizeof(proto::Ring), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  err = p == MAP_FAILED ? errno : 0;
  close(fd);
  if (p == MAP_FAILED) return nullptr;
  auto* r = static_cast<proto::Ring*>(p);
  if (fresh || r->h.magic != proto::kRingMagic || r->h.version != proto::kRingVersion) {
    r->h.magic = proto::kRingMagic;
    r->h.version = proto::kRingVersion;
    r->h.next.store(1);  // seq 0 is never used, so "next - 1" is always a real block or none
  }
  return r;
}

const proto::Ring* open_ring(const char* name, int& err) noexcept {
  const int fd = shm_open(name, O_RDONLY, 0);
  if (fd == -1) {
    err = errno;
    return nullptr;
  }
  void* p = mmap(nullptr, sizeof(proto::Ring), PROT_READ, MAP_SHARED, fd, 0);
  err = p == MAP_FAILED ? errno : 0;
  close(fd);
  if (p == MAP_FAILED) return nullptr;
  auto* r = static_cast<const proto::Ring*>(p);
  if (r->h.magic != proto::kRingMagic || r->h.version != proto::kRingVersion) {
    munmap(p, sizeof(proto::Ring));
    err = EAGAIN;  // the writer has not initialised it yet
    return nullptr;
  }
  return r;
}

void close_ring(const proto::Ring* r) noexcept {
  if (r) munmap(const_cast<proto::Ring*>(r), sizeof(proto::Ring));
}

proto::Dir* open_dir(bool writable, int& err) noexcept {
  const int fd = shm_open(proto::kDir, writable ? (O_RDWR | O_CREAT) : O_RDONLY, 0644);
  if (fd == -1) {
    err = errno;
    return nullptr;
  }
  struct stat st {};
  if (writable && fstat(fd, &st) == 0 && st.st_size < static_cast<off_t>(sizeof(proto::Dir)) &&
      ftruncate(fd, sizeof(proto::Dir)) == -1) {
    err = errno;
    close(fd);
    return nullptr;
  }
  void* p = mmap(nullptr, sizeof(proto::Dir), writable ? (PROT_READ | PROT_WRITE) : PROT_READ, MAP_SHARED, fd, 0);
  err = p == MAP_FAILED ? errno : 0;
  close(fd);
  if (p == MAP_FAILED) return nullptr;
  auto* d = static_cast<proto::Dir*>(p);
  if (writable && d->magic != proto::kDirMagic) d->magic = proto::kDirMagic;
  return d;
}

} // namespace po::qnx
