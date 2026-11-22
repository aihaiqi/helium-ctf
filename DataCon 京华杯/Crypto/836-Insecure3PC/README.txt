Insecure3PC

You are P0. The server runs honest P1 and P2. The three parties run ctf.mpc.
P1 writes the nonzero MPC result to its key. If the computation aborts,
P1 writes its own 21-bit input instead. A zero result deletes the key.
After the MPC run, an AES challenge asks you to decrypt a random block
using that key. A correct answer reveals the flag.

The server exposes one TCP entry, HOST:PORT, supplied by the platform.
Start the supplied bridge on your own machine:

    python3 connect.py HOST PORT

For a platform TCP endpoint reached through TLS/SNI on port 443, use:

    python3 connect.py HOST 443 --tls

The bridge opens local ports 12000-12002 for MP-SPDZ and 1337 for the
AES challenge. Install the build dependencies on Ubuntu 24.04:

    sudo apt-get update
    sudo apt-get install -y build-essential clang make libboost-filesystem-dev libboost-iostreams-dev libgmp-dev libsodium-dev libssl-dev python3

In another terminal, build and run the supplied P0 source:

    tar xf mp-spdz-vulnerable-source.tar.gz
    cd mp-spdz
    printf 'MY_CFLAGS=-DINSECURE\n' > CONFIG.mine
    make -j4 malicious-rep-ring-party.x
    ./compile.py -R 64 ctf
    ./malicious-rep-ring-party.x 0 -h 127.0.0.1 -pn 12000 -I -u ctf

Enter your 21-bit nonnegative input when asked. You may modify and rebuild
this source. The protocol requires P0 to connect outward only.

After the MPC run, connect to the local challenge endpoint:

    nc 127.0.0.1 1337

You receive an AES-128-ECB ciphertext. The key is the server's key value
encoded as a 16-byte big-endian integer. Reply with the decrypted block
as a decimal nonnegative integer. A wrong answer deletes the current key.
