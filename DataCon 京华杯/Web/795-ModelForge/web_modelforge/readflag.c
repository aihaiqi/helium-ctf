#include <fcntl.h>
#include <unistd.h>

int main(void) {
    char buf[4096];
    int fd = open("/flag", O_RDONLY);
    if (fd < 0) return 1;
    ssize_t n;
    while ((n = read(fd, buf, sizeof buf)) > 0)
        if (write(1, buf, (size_t)n) != n) return 1;
    return 0;
}
