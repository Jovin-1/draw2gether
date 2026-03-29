import requests
import time

BASE_URL = "http://localhost:8000"

print("--- Starting Draw2Gether Flow Test ---")

# 1. Register User A (Drawer)
print("\n1. Registering User A...")
res = requests.post(f"{BASE_URL}/NewServlet", data={"value1": "Alice", "value2": "password123"}, allow_redirects=False)
print(f"   Sign Up Status: {res.status_code}, Redirects to -> {res.headers.get('location')}")

# 2. Register User B (Guessor)
print("\n2. Registering User B...")
res = requests.post(f"{BASE_URL}/NewServlet", data={"value1": "Bob", "value2": "password123"}, allow_redirects=False)
print(f"   Sign Up Status: {res.status_code}, Redirects to -> {res.headers.get('location')}")

# 3. Both join the game room
print("\n3. Users joining the game room...")
requests.post(f"{BASE_URL}/player", data={"action": "register", "username": "Alice"})
requests.post(f"{BASE_URL}/player", data={"action": "register", "username": "Bob"})
print("   Joined.")

# 4. Assign Roles
print("\n4. Assigning roles...")
requests.post(f"{BASE_URL}/game", data={"action": "assignRoles", "username": "Alice"})

role_a = requests.get(f"{BASE_URL}/player?username=Alice").text
role_b = requests.get(f"{BASE_URL}/player?username=Bob").text
print(f"   Alice is playing as: {role_a}")
print(f"   Bob is playing as: {role_b}")

# Drawer is the first user (Alice)
drawer = "Alice" if role_a =='"drawer"' or role_a.strip() == 'drawer' else "Bob"
guessor = "Bob" if drawer == "Alice" else "Alice"

# 5. Set Word
print(f"\n5. {drawer} selects a word (e.g., 'cat')...")
requests.post(f"{BASE_URL}/game", data={"action": "setWord", "word": "cat"})

# 6. Start Game
print("\n6. Starting the game round...")
requests.post(f"{BASE_URL}/game", data={"action": "start", "username": drawer})
status = requests.get(f"{BASE_URL}/game?rolesAssigned=true").json()
print(f"   Round Active: {status.get('roundActive')}")

# 7. Drawer draws a line
print(f"\n7. {drawer} draws a line on the canvas...")
res = requests.post(f"{BASE_URL}/drawing", data={
    "username": drawer,
    "tool": "draw",
    "color": "black",
    "x1": 10, "y1": 10,
    "x2": 50, "y2": 50
})
drawings = requests.get(f"{BASE_URL}/drawing").json()
print(f"   Canvas now has {len(drawings)} stroke(s) saved.")

# 8. Guessor guesses wrong
print(f"\n8. {guessor} guesses 'dog' in the chat...")
res = requests.post(f"{BASE_URL}/game", data={"action": "guess", "username": guessor, "message": "dog"})
print(f"   Result: {res.json()}")

# 9. Guessor guesses right
print(f"\n9. {guessor} guesses 'cat' in the chat...")
res = requests.post(f"{BASE_URL}/game", data={"action": "guess", "username": guessor, "message": "cat"})
print(f"   Result: {res.json()}")

# 10. Check Game Status
print("\n10. Checking game status after correct guess...")
status = requests.get(f"{BASE_URL}/game?rolesAssigned=true").json()
print(f"    Round Over status: {status.get('roundOver')} (True means game round ended successfully)")

print("\n--- Test Complete ---")
