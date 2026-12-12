// The STATE-PROTOCOL v1 object (docs/STATE-PROTOCOL.md) from a StateView.
// pullover's read() and the bridge both format with this one function.
#pragma once

#include "common/proto.h"

#include <cstdio>

namespace po::statejson {

// `seq` is passed separately: the bridge numbers its own objects per boot_id.
inline int format(char* buf, std::size_t n, const proto::StateView& v, std::uint64_t seq, const char* qnx) noexcept {
  return std::snprintf(
      buf, n,
      "{\"v\":1,\"seq\":%llu,\"boot_id\":\"%s\",\"state\":\"%s\",\"since_ms\":%llu,\"age_ms\":%llu,"
      "\"pattern\":\"%s\",\"trend\":\"%s\",\"ref\":\"%s\",\"ai\":\"%s\",\"side\":\"%s\",\"source\":\"%s\","
      "\"procs\":{\"mic\":%d,\"listener\":%d,\"pullover\":%d,\"classifier\":%d,\"tunes\":%d},\"qnx\":\"%s\"}",
      static_cast<unsigned long long>(seq), v.boot_id, proto::pub_name(v.state),
      static_cast<unsigned long long>(v.since_ms), static_cast<unsigned long long>(v.age_ms),
      proto::pattern_name(v.pattern), proto::trend_name(proto::shown_trend(v)), proto::ref_name(v.ref), proto::ai_name(v.ai),
      v.side ? "left" : "right",
      proto::source_name(v.source), v.pid_mic, v.pid_listener, v.pid_pullover, v.pid_classifier, v.pid_tunes, qnx);
}

} // namespace po::statejson
