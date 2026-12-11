#include "qnx/qnx.hpp"

#include <cerrno>
#include <fcntl.h>
#include <new>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

namespace po::qnx {

namespace {

// Opens one of our shared-memory objects. Every one of them is owned by root, mode 0644,
// and made by po_shm_init at boot before any other process starts. A root writer makes a
// missing object itself with O_EXCL. An existing object is accepted only when root owns
// it and neither group nor others may write it; anything else is refused with err = EPERM
// and left alone (never unlinked or replaced, which would race whoever made it).
int open_root_shm(const char* name, bool writable, std::size_t size, int& err, ShmInfo* info) noexcept {
  ShmInfo local{};
  ShmInfo& in = info ? *info : local;
  in = ShmInfo{};
  int fd = -1;
  if (writable && geteuid() == 0) {
    fd = shm_open(name, O_RDWR | O_CREAT | O_EXCL, 0644);
    if (fd != -1) {
      in.created = true;
      fchmod(fd, 0644);
    } else if (errno != EEXIST) {
      err = errno;
      return -1;
    }
  }
  if (fd == -1) fd = shm_open(name, writable ? O_RDWR : O_RDONLY, 0);
  if (fd == -1) {
    err = errno;
    return -1;
  }
  struct stat st {};
  if (fstat(fd, &st) == -1) {
    err = errno;
    close(fd);
    return -1;
  }
  in.owner = static_cast<unsigned>(st.st_uid);
  in.mode = static_cast<unsigned>(st.st_mode & 07777);
  if (st.st_uid != 0 || (st.st_mode & (S_IWGRP | S_IWOTH)) != 0) {
    err = EPERM;
    close(fd);
    return -1;
  }
  in.fresh = st.st_size < static_cast<off_t>(size);
  if (writable && in.fresh && ftruncate(fd, static_cast<off_t>(size)) == -1) {
    err = errno;
    close(fd);
    return -1;
  }
  err = 0;
  return fd;
}

} // namespace

proto::Ring* create_ring(const char* name, int& err, ShmInfo* info) noexcept {
  // Reopen without truncating: after a restart the writer continues the old sequence, so a
  // reader never sees the sequence go backwards.
  ShmInfo local{};
  ShmInfo& in = info ? *info : local;
  const int fd = open_root_shm(name, true, sizeof(proto::Ring), err, &in);
  if (fd == -1) return nullptr;
  void* p = mmap(nullptr, sizeof(proto::Ring), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  err = p == MAP_FAILED ? errno : 0;
  close(fd);
  if (p == MAP_FAILED) return nullptr;
  auto* r = static_cast<proto::Ring*>(p);
  if (in.fresh || r->h.magic != proto::kRingMagic || r->h.version != proto::kRingVersion) {
    r->h.magic = proto::kRingMagic;
    r->h.version = proto::kRingVersion;
    r->h.next.store(1);  // seq 0 is never used, so "next - 1" is always a real block or none
  }
  return r;
}

const proto::Ring* open_ring(const char* name, int& err, ShmInfo* info) noexcept {
  const int fd = open_root_shm(name, false, sizeof(proto::Ring), err, info);
  if (fd == -1) return nullptr;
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

proto::Dir* open_dir(bool writable, int& err, ShmInfo* info) noexcept {
  // Only root can write /po_dir. The listener opens it for writing while it is still root
  // and keeps the mapping after it drops to its own uid.
  const int fd = open_root_shm(proto::kDir, writable, sizeof(proto::Dir), err, info);
  if (fd == -1) return nullptr;
  void* p = mmap(nullptr, sizeof(proto::Dir), writable ? (PROT_READ | PROT_WRITE) : PROT_READ, MAP_SHARED, fd, 0);
  err = p == MAP_FAILED ? errno : 0;
  close(fd);
  if (p == MAP_FAILED) return nullptr;
  auto* d = static_cast<proto::Dir*>(p);
  if (writable && d->magic != proto::kDirMagic) d->magic = proto::kDirMagic;
  return d;
}

void close_dir(const proto::Dir* d) noexcept {
  if (d) munmap(const_cast<proto::Dir*>(d), sizeof(proto::Dir));
}

proto::BridgeKey* open_key(bool writable, bool create, unsigned owner, int& err, ShmInfo* info) noexcept {
  ShmInfo local{};
  ShmInfo& in = info ? *info : local;
  int fd = -1;
  if (create) {
    fd = shm_open(proto::kBridgeKey, O_RDWR | O_CREAT | O_EXCL, 0400);
    if (fd != -1) {
      in.created = true;
      if (ftruncate(fd, sizeof(proto::BridgeKey)) != 0 || fchown(fd, owner, owner) != 0 || fchmod(fd, 0400) != 0) {
        err = errno;
        close(fd);
        return nullptr;
      }
    } else if (errno != EEXIST) {
      err = errno;
      return nullptr;
    }
  }
  if (fd == -1) fd = shm_open(proto::kBridgeKey, writable ? O_RDWR : O_RDONLY, 0);
  if (fd == -1) {
    err = errno;
    return nullptr;
  }
  struct stat st {};
  if (fstat(fd, &st) != 0) {
    err = errno;
    close(fd);
    return nullptr;
  }
  in.owner = static_cast<unsigned>(st.st_uid);
  in.mode = static_cast<unsigned>(st.st_mode & 07777);
  if (in.owner != owner || in.mode != 0400 || st.st_size < static_cast<off_t>(sizeof(proto::BridgeKey))) {
    err = EPERM;  // planted or changed: never used
    close(fd);
    return nullptr;
  }
  void* p = mmap(nullptr, sizeof(proto::BridgeKey), writable ? (PROT_READ | PROT_WRITE) : PROT_READ, MAP_SHARED, fd, 0);
  err = p == MAP_FAILED ? errno : 0;
  close(fd);
  return p == MAP_FAILED ? nullptr : static_cast<proto::BridgeKey*>(p);
}

void close_key(const proto::BridgeKey* k) noexcept {
  if (k) munmap(const_cast<proto::BridgeKey*>(k), sizeof(proto::BridgeKey));
}

} // namespace po::qnx
