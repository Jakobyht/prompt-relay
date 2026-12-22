/* macOS, one MCP stdin connection. This process never parses prompts or opens
 * sockets. The same PID becomes the Python worker when stdin is readable.
 * Exit on an empty, closed input pipe without waking Python again.
 */
#include <errno.h>
#ifndef RELAY_PYTHON
#error "Set RELAY_PYTHON to the trusted absolute Python 3 executable"
#endif
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/stat.h>
#include <unistd.h>

int main(void) {
    for (;;) {
        fd_set readset;
        FD_ZERO(&readset);
        FD_SET(STDIN_FILENO, &readset);
        if (select(STDIN_FILENO + 1, &readset, NULL, NULL, NULL) > 0) break;
        if (errno != EINTR) return 1;
    }
    struct stat input;
    int bytes = 0;
    if (fstat(STDIN_FILENO, &input) == 0 && S_ISFIFO(input.st_mode)
            && ioctl(STDIN_FILENO, FIONREAD, &bytes) == 0 && bytes == 0) return 0;
    char path[PATH_MAX], resolved[PATH_MAX];
    uint32_t len = sizeof(path);
    if (_NSGetExecutablePath(path, &len) != 0 || !realpath(path, resolved)) return 1;
    char *file = strrchr(resolved, '/');
    if (!file || sizeof(resolved) - (size_t)(file - resolved) < sizeof("/relay.py")) return 1;
    memcpy(file, "/relay.py", sizeof("/relay.py"));
    execl(RELAY_PYTHON, RELAY_PYTHON, "-I", "-S",
          resolved, "--resume-stdio", (char *)NULL);
    return 1;
}
