from ast import literal_eval
from pwn import remote
import sys

RING_SIZE = 64
MAX_INT = 2**RING_SIZE

def apply_permutation(Shares: list, pi: list):
    ret = []
    for i in range(len(Shares)):
        ret.append(Shares[pi[i]])
    return ret

if (len(sys.argv) != 3):
    print("Usage: python client.py <host> <port>")
    exit()

HOST = sys.argv[1]
PORT = int(sys.argv[2])

conn = remote(HOST, PORT)

conn.recvuntil(b"Give me your 20 cards in format like '[1, 2, 3, ...]': ")
my_cards = [13] * 20
conn.sendline(str(my_cards).encode())

conn.recvuntil(b"Here are your shares: \n")
shares = conn.recvline().decode().strip()
shares = literal_eval(shares)

conn.recvuntil(b"Here are your random tags: \n")
randoms = conn.recvline().decode().strip()
randoms = literal_eval(randoms)

conn.recvuntil(b"Here is your permutation shared with P1: \n")
pi_01 = conn.recvline().decode().strip()
pi_01 = literal_eval(pi_01)

conn.recvuntil(b"Here are your masks shared with P1: \n")
masks = conn.recvline().decode().strip()
masks = literal_eval(masks)

conn.recvuntil(b"Give me your shuffled shares for P2: ")

shares = apply_permutation(shares, pi_01)
randoms = apply_permutation(randoms, pi_01)

send_shares = []
send_randoms = []

for i in range(20):
    send_shares.append((shares[i][1] + masks[i]) % MAX_INT)
    send_randoms.append((randoms[i][1] + masks[i + 20]) % MAX_INT)

conn.sendline(str(send_shares).encode())

conn.recvuntil(b"Give me your shuffled random tags for P2: ")
conn.sendline(str(send_randoms).encode())

conn.interactive()