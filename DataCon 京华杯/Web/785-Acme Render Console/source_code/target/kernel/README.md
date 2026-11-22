# Prebuilt guest kernel

`bzImage` is the Linux 6.6.1 guest kernel used by the challenge. It is
prebuilt so normal challenge-image builds do not compile an entire kernel.

SHA-256: `d0f34c2c091976cb2c7cf670c63d5927b76ed284afbd744c86186882c97affcb`

The adjacent `Dockerfile` is the reproducible build recipe. Build that image,
create a stopped container from it, and copy `/out/bzImage` back into this
directory whenever the kernel configuration changes.
