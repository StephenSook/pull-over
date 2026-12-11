// S0 probe 8 helper: a do-nothing long-running component for a private SLM
// instance. It records each start in /tmp/s0/p8_starts so restarts can be counted.
#include "s0.h"

#include <cstdio>
#include <ctime>

int main(int argc, char** argv) {
    if (FILE* f = std::fopen("/tmp/s0/p8_starts", "a")) {
        std::fprintf(f, "start pid=%d uid=%d arg=%s\n", (int)getpid(), (int)getuid(), argc > 1 ? argv[1] : "-");
        std::fclose(f);
    }
    for (;;) pause();
}
