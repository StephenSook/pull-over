// S0 probe 9: the QNX C++ toolchain builds and runs C++20 (span, array,
// concepts, constexpr) on the guest.
#include "s0.h"

#include <array>
#include <concepts>
#include <cstdint>
#include <numeric>
#include <span>

namespace {

template <typename T>
concept Sample = std::integral<T> || std::floating_point<T>;

template <Sample T>
constexpr T sum(std::span<const T> xs) {
    T acc{};
    for (T x : xs) acc += x;
    return acc;
}

constexpr std::array<std::int16_t, 8> kRamp{1, 2, 3, 4, 5, 6, 7, 8};
constexpr std::int16_t kRampSum = sum<std::int16_t>(kRamp);
static_assert(kRampSum == 36, "constexpr sum over a span");

consteval int block_samples(int rate_hz, int ms) { return rate_hz * ms / 1000; }
static_assert(block_samples(16000, 64) == 1024);

}  // namespace

int main() {
    std::array<float, 4> v{0.5f, 0.25f, 0.125f, 0.125f};
    const float s = sum<float>(std::span<const float>(v));
    const auto half = std::span<const float>(v).first(2);
    s0::info("TOOLCHAIN __cplusplus=%ld gcc=%s", (long)__cplusplus, __VERSION__);
    s0::check(kRampSum == 36, "p9.constexpr_span_sum", "sum=%d", (int)kRampSum);
    s0::check(s == 1.0f, "p9.runtime_span_sum", "sum=%.3f", (double)s);
    s0::check(half.size() == 2, "p9.span_first", "size=%zu", half.size());
    s0::check(block_samples(16000, 64) == 1024, "p9.consteval", "samples=%d", block_samples(16000, 64));
    return s0::exit_code();
}
