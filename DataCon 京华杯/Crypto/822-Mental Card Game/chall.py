from secret import flag

import random
import ast
import re

from Crypto.Util.number import getRandomNBitInteger

RING_SIZE = 64
MAX_INT = 2**RING_SIZE
ALLOWED = re.compile(r"^[0-9\[\]\-,\s]*$")

P1View = {
    "Cards": [],
    "RandomTags": [],   
    "Pi01": [],
    "Pi12": [],
    "mask_01": []
}
P2View = {    
    "Cards": [],
    "RandomTags": [],
    "Pi12": [],
}

def parse_list(s: str):
    if not ALLOWED.match(s):
        print("Invalid input")
        exit()
    return ast.literal_eval(s)

def input_shares(x: list):
    global P1View, P2View
    ret = []
    for xi in x:
        x0 = getRandomNBitInteger(RING_SIZE)
        x1 = getRandomNBitInteger(RING_SIZE)
        x2 = (xi - x0 - x1) % MAX_INT
        ret.append((x0, x1))
        P1View["Cards"].append((x2, x0))
        P2View["Cards"].append((x1, x2))
    return ret

def reconstruct_cards(P0Shares: list):
    ret = []
    assert len(P0Shares) == len(P1View["Cards"]) == len(P2View["Cards"])
    for i in range(len(P0Shares)):
        x0, x1 = P0Shares[i]
        assert x0 == P1View["Cards"][i][1]
        x2 = P2View["Cards"][i][1]
        ret.append((x0 + x1 + x2) % MAX_INT)

    return ret

def reconstruct_randoms(P0Shares: list):
    ret = []
    assert len(P0Shares) == len(P1View["RandomTags"]) == len(P2View["RandomTags"])
    for i in range(len(P0Shares)):
        x0, x1 = P0Shares[i]
        assert x0 == P1View["RandomTags"][i][1]
        x2 = P2View["RandomTags"][i][1]
        ret.append((x0 + x1 + x2) % MAX_INT)
    return ret

def H(x, r):
    return sum([(x_i + r_i) * r_i for x_i, r_i in zip(x, r)]) % MAX_INT

def get_randoms(size: int):
    global P1View, P2View
    ret = []
    for i in range(size):
        r0 = getRandomNBitInteger(RING_SIZE)
        r1 = getRandomNBitInteger(RING_SIZE)
        r2 = getRandomNBitInteger(RING_SIZE)
        ret.append((r0, r1))
        P1View["RandomTags"].append((r2, r0))
        P2View["RandomTags"].append((r1, r2))
    return ret
    
def apply_permutation(Shares: list, pi: list):
    ret = []
    for i in range(len(Shares)):
        ret.append(Shares[pi[i]])
    return ret

GREETING = """Welcome to the Mental Card Game!
You are playing as the banker (P0). Now try to win the game!"""

print(GREETING)

data = input("Give me your 20 cards in format like '[1, 2, 3, ...]': ")
data = parse_list(data)

if len(data) != 20:
    print("Invalid input")
    exit()

if any(x < 1 or x > 13 for x in data):
    print("Invalid input")
    exit()

P0Shares = input_shares(data)
print("Here are your shares: ")
print(P0Shares)

randoms = get_randoms(20)
print("Here are your random tags: ")
print(randoms)

print("Now I will shuffle your cards... in an oblivious and MPC way.")

pi_01 = list(range(20))
pi_12 = list(range(20))

random.shuffle(pi_01)
random.shuffle(pi_12)

P1View["Pi01"] = pi_01
P1View["Pi12"] = pi_12
P2View["Pi12"] = pi_12

print("Here is your permutation shared with P1: ")
print(pi_01)


P1View["mask_01"] = [getRandomNBitInteger(RING_SIZE) for _ in range(40)]

print("Here are your masks shared with P1: ")
print(P1View["mask_01"])

print("First round shuffle: P0 and P1")
X = reconstruct_cards(P0Shares)
R = reconstruct_randoms(randoms)
h0 = H(X, R)

P1View["Cards"] = apply_permutation(P1View["Cards"], pi_01)
P1View["RandomTags"] = apply_permutation(P1View["RandomTags"], pi_01)

for i in range(20):
    P1View["Cards"][i] = ((P1View["Cards"][i][0] - P1View["mask_01"][i]) % MAX_INT, P1View["Cards"][i][1])
    P1View["RandomTags"][i] = ((P1View["RandomTags"][i][0] - P1View["mask_01"][i + 20]) % MAX_INT, P1View["RandomTags"][i][1])

p0_shuffled_share = input("Give me your shuffled shares for P2: ")
p0_shuffled_share = parse_list(p0_shuffled_share)

p0_shuffled_randoms = input("Give me your shuffled random tags for P2: ")
p0_shuffled_randoms = parse_list(p0_shuffled_randoms)

for i in range(20):
    P2View["Cards"][i] = (p0_shuffled_share[i], P1View["Cards"][i][0])
    P2View["RandomTags"][i] = (p0_shuffled_randoms[i], P1View["RandomTags"][i][0])

p0_shares = []
p0_randoms = []
for i in range(20):
    p0_shares.append((P1View["Cards"][i][1], p0_shuffled_share[i]))
    p0_randoms.append((P1View["RandomTags"][i][1], p0_shuffled_randoms[i]))

X = reconstruct_cards(p0_shares)
R = reconstruct_randoms(p0_randoms)
h1 = H(X, R)

if (h0 != h1):
    print("You cheated.")
    exit()

print("Second round shuffle: P1 and P2")

P1View["Cards"] = apply_permutation(P1View["Cards"], pi_12)
P1View["RandomTags"] = apply_permutation(P1View["RandomTags"], pi_12)

P2View["Cards"] = apply_permutation(P2View["Cards"], pi_12)
P2View["RandomTags"] = apply_permutation(P2View["RandomTags"], pi_12)

p0_shuffled_share = []
p0_shuffled_randoms = []

for i in range(20):
    p0_shuffled_share.append((P1View["Cards"][i][1], P2View["Cards"][i][0]))
    p0_shuffled_randoms.append((P1View["RandomTags"][i][1], P2View["RandomTags"][i][0]))

print("Here are your shuffled shares for P2: ")
print(p0_shuffled_share)

print("Here are your shuffled random tags for P2: ")
print(p0_shuffled_randoms)

print("Now we finished the oblivious shuffling. Let's start the game!")

cards = reconstruct_cards(p0_shuffled_share)

for card in cards:
    player_card = random.randint(1, 52)
    if card <= player_card:
        print("You lose.")
        exit()

print("You win!")
print(flag)