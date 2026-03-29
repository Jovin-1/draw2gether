from fastapi import FastAPI, Request, Form, Depends, HTTPException, BackgroundTasks, Query
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import time
import random
import os
import string
from typing import List, Dict, Optional
from pydantic import BaseModel
import models

app = FastAPI()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

models.init_db()

def get_db():
    db = models.SessionLocal()
    try:
        yield db
    finally:
        db.close()

class GameState:
    def __init__(self, room_code: str, is_private: bool, max_rounds: int, duration: int):
        self.room_code = room_code
        self.is_private = is_private
        self.draw_actions = []
        self.chat_messages = []
        self.players = []
        self.drawer = None
        self.last_drawer = None
        self.roles_assigned = False
        self.round_active = False
        self.round_over = False
        self.correct_word = "apple"
        self.correct_guessers = set()
        self.start_time = 0
        self.scores = {}
        
        self.host = None
        self.max_rounds = max_rounds
        self.current_round = 1
        self.duration = duration
        self.custom_words = []
        self.turn_queue = []
        self.game_over = False

    def rotate_drawer(self):
        """Unified logic to pick the next drawer and advance rounds."""
        if len(self.players) < 2:
            self.roles_assigned = False
            self.round_active = False
            self.round_over = True
            self.drawer = None
            return "Not enough players"

        if not self.turn_queue:
            # Cycle finished or game just starting
            if self.drawer is not None:
                self.current_round += 1
            
            if self.current_round > self.max_rounds:
                self.game_over = True
                self.round_over = True
                self.roles_assigned = False
                return "Game Over"

            # Rebuild and shuffle
            self.turn_queue = list(self.players)
            random.shuffle(self.turn_queue)

        # Pick next drawer who is still in the game
        new_drawer = None
        while self.turn_queue:
            candidate = self.turn_queue.pop(0)
            if candidate in self.players:
                new_drawer = candidate
                break
        
        if not new_drawer:
            # In case queue was full of players who left, try one more time
            self.turn_queue = list(self.players)
            random.shuffle(self.turn_queue)
            new_drawer = self.turn_queue.pop(0)

        self.drawer = new_drawer
        self.last_drawer = new_drawer
        self.roles_assigned = True
        self.round_over = False
        self.round_active = False
        self.start_time = 0
        self.correct_guessers.clear()
        self.draw_actions.clear()
        return "Success"

rooms: Dict[str, GameState] = {}

app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

def get_room(room_code: str) -> GameState:
    if not room_code or room_code not in rooms:
        return None
    return rooms[room_code]

# Serve HTML files from the root
@app.get("/", response_class=HTMLResponse)
@app.get("/home.html", response_class=HTMLResponse)
async def get_home():
    with open(os.path.join(BASE_DIR, "static/home.html"), "r") as f:
        return f.read()

@app.get("/play.html", response_class=HTMLResponse)
async def get_play():
    with open(os.path.join(BASE_DIR, "static/play.html"), "r") as f:
        return f.read()

@app.get("/private.html", response_class=HTMLResponse)
async def get_private():
    with open(os.path.join(BASE_DIR, "static/private.html"), "r") as f:
        return f.read()

@app.get("/new.html", response_class=HTMLResponse)
async def get_new():
    with open(os.path.join(BASE_DIR, "static/new.html"), "r") as f:
        return f.read()

@app.get("/newer.html", response_class=HTMLResponse)
async def get_newer():
    with open(os.path.join(BASE_DIR, "static/newer.html"), "r") as f:
        return f.read()

@app.post("/create_room")
async def create_room(
    host: str = Form(...),
    max_rounds: int = Form(3),
    duration: int = Form(60),
    is_private: str = Form("false")
):
    code = ''.join(random.choices(string.ascii_uppercase, k=4))
    rooms[code] = GameState(code, is_private.lower() == "true", max_rounds, duration)
    rooms[code].host = host
    return {"room": code}

@app.post("/join_room")
async def join_room(room: str = Form(...)):
    code = room.upper()
    if code in rooms:
        game = rooms[code]
        limit = 30 if game.is_private else 8
        if len(game.players) >= limit:
            return JSONResponse(status_code=400, content={"error": f"Room is full (Cap: {limit} players)"})
        return {"status": "ok", "room": code}
    return JSONResponse(status_code=404, content={"error": "Room not found"})

@app.post("/join_random")
async def join_random():
    for code, r in rooms.items():
        if not r.is_private and not r.game_over and len(r.players) < 8:
            return {"room": code}
    code = ''.join(random.choices(string.ascii_uppercase, k=4))
    r_rounds = random.choice([1, 3, 5, 10])
    r_dur = random.choice([30, 60, 90, 120])
    rooms[code] = GameState(code, False, r_rounds, r_dur)
    return {"room": code}

@app.post("/custom_word")
async def post_custom_word(room: str = Form(...), word: str = Form(...)):
    game = get_room(room)
    if game and word and word.strip() not in game.custom_words:
        game.custom_words.append(word.strip())
    return {"status": "ok"}

class DrawSegment(BaseModel):
    room: str
    username: str
    tool: str
    color: str
    x1: float
    y1: float
    x2: float
    y2: float

@app.post("/drawing/batch")
async def post_drawing_batch(segments: List[DrawSegment]):
    if not segments: return {"status": "ok"}
    roomcode = segments[0].room
    game = get_room(roomcode)
    if game:
        for seg in segments:
            game.draw_actions.append(seg.dict())
    return {"status": "ok"}

@app.post("/drawing")
async def post_drawing(
    request: Request,
    room: str = Form(...),
    clear: Optional[str] = Form(None)
):
    game = get_room(room)
    if not game: return JSONResponse(status_code=404, content={"error": "Room error"})
    if clear == "1":
        game.draw_actions.clear()
        return {"status": "ok"}
    return JSONResponse(status_code=400, content={"error": "Missing parameters"})

@app.get("/drawing")
async def get_drawing(room: str = Query(...)):
    game = get_room(room)
    return game.draw_actions if game else []

@app.post("/chat")
async def post_chat(room: str = Form(...), username: str = Form(...), message: str = Form(...)):
    game = get_room(room)
    if game:
        game.chat_messages.append({"username": username, "message": message})
    return {"status": "ok"}

@app.get("/chat")
async def get_chat(room: str = Query(...)):
    game = get_room(room)
    return game.chat_messages if game else []

@app.post("/player")
async def post_player(room: str = Form(...), action: str = Form(...), username: str = Form(...)):
    game = get_room(room)
    if not game: return JSONResponse(status_code=404, content={"error": "Room error"})
    
    if action == "register":
        if username not in game.players:
            game.players.append(username)
            if username not in game.scores:
                game.scores[username] = 0
            if not game.host:
                game.host = username
        return PlainTextResponse("OK")
    
    if action == "leave":
        if username in game.players:
            game.players.remove(username)
        if username in game.scores:
            del game.scores[username]
        if username in game.correct_guessers:
            game.correct_guessers.remove(username)
        if username in game.turn_queue:
            game.turn_queue.remove(username)
            
        if username == game.drawer or len(game.players) < 2:
            game.round_over = True
            game.round_active = False
            game.roles_assigned = False
            game.correct_guessers.clear()
            game.draw_actions.clear()
            game.start_time = 0
            game.drawer = None
                
        if len(game.players) == 0:
            rooms.pop(room, None) # Delete dead empty rooms!
            
        return PlainTextResponse("Left")
    
    if action == "confirmRoles":
        result = game.rotate_drawer()
        if result == "Success":
            return "Roles confirmed"
        return result
    
    return JSONResponse(status_code=400, content={"error": "Unknown action"})

@app.get("/player")
async def get_player(room: str = Query(...), username: str = Query(...), checkRoles: Optional[str] = None):
    game = get_room(room)
    if not game: return PlainTextResponse("error")
    
    if checkRoles == "true":
        return {"rolesConfirmed": game.roles_assigned}
    
    role = "drawer" if username == game.drawer else "guessor"
    return PlainTextResponse(role)

@app.post("/game")
async def post_game(room: str = Form(...), action: str = Form(...), username: Optional[str] = Form(None), word: Optional[str] = Form(None), message: Optional[str] = Form(None)):
    game = get_room(room)
    if not game: return JSONResponse(status_code=404, content={"error": "Room error"})
    
    if action == "assignRoles":
        if len(game.players) < 2:
            return JSONResponse(status_code=400, content={"error": "Need at least 2 players"})
        
        # If roles are already assigned and round is not over, don't re-rotate
        if game.roles_assigned and not game.round_over:
            return PlainTextResponse("Roles already assigned")
            
        result = game.rotate_drawer()
        if result == "Success":
            return PlainTextResponse("Roles assigned")
        return result
    
    if action == "start":
        if len(game.players) < 2:
            return JSONResponse(status_code=400, content={"error": "Need at least 2 players"})
        if game.roles_assigned and not game.round_over:
            game.round_active = True
            return "Game started"
        return "Cannot start yet"
    
    if action == "endRound":
        if game.round_active and not game.round_over:
            game.round_over = True
            game.round_active = False
            game.roles_assigned = False
            game.correct_guessers.clear()
            game.draw_actions.clear()
        return "Round ended"
    
    if action == "guess":
        if not game.roles_assigned or game.round_over or not message:
            return {"status": "invalid"}
        
        if game.correct_word.lower() == message.strip().lower():
            if username not in game.correct_guessers:
                game.correct_guessers.add(username)
                
                # Calculate points
                elapsed = time.time() - game.start_time if game.start_time > 0 else 0
                remaining = max(0, int(game.duration - elapsed))
                game.scores[username] = game.scores.get(username, 0) + remaining
                
                if game.drawer:
                    game.scores[game.drawer] = game.scores.get(game.drawer, 0) + 10

            total_guessers = len([p for p in game.players if p != game.drawer])
            
            if len(game.correct_guessers) >= total_guessers:
                game.round_over = True
                game.roles_assigned = False
                game.round_active = False
                game.correct_guessers.clear()
                game.draw_actions.clear()
            
            return {"status": "correct", "winner": username}
        return {"status": "wrong"}
    
    if action == "setWord":
        if word:
            game.correct_word = word.strip()
            return f"Word set: {game.correct_word}"
        return JSONResponse(status_code=400, content={"error": "Word required"})
    
    return JSONResponse(status_code=400, content={"error": "Unknown action"})

@app.get("/game")
async def get_game_status(room: str = Query(...), rolesAssigned: str = "false", username: Optional[str] = Query(None)):
    game = get_room(room)
    if not game: return JSONResponse(status_code=404, content={"error": "Room error"})
    
    response = {
        "rolesAssigned": game.roles_assigned,
        "roundOver": game.round_over,
        "roundActive": game.round_active,
        "gameOver": game.game_over,
        "host": game.host,
        "currentRound": game.current_round,
        "maxRounds": game.max_rounds
    }
    
    if username is not None:
        response["role"] = "drawer" if username == game.drawer else "guessor"

    if rolesAssigned == "true":
        return response
    return JSONResponse(status_code=400, content={"error": "Unknown query"})

@app.get("/leaderboard")
async def get_leaderboard(room: str = Query(...)):
    game = get_room(room)
    if not game: return []
    sorted_scores = sorted(game.scores.items(), key=lambda x: x[1], reverse=True)
    return [{"username": k, "score": v} for k, v in sorted_scores]

@app.post("/timer")
async def post_timer(room: str = Form(...), action: str = Form(...)):
    game = get_room(room)
    if not game: return JSONResponse(status_code=404, content={"error": "Room error"})
    if action == "start":
        game.start_time = time.time()
    return {"status": "ok"}

@app.get("/timer")
async def get_timer(room: str = Query(...)):
    game = get_room(room)
    if not game: return {"running": False, "time": 0}
    if game.game_over:
        return {"running": False, "time": 0, "roundOver": True, "gameOver": True}
        
    if game.round_over:
        game.start_time = 0
        return {"running": False, "time": 0, "roundOver": True}
    
    if game.start_time == 0:
        return {"running": False, "time": 0, "roundOver": False}
    
    elapsed = time.time() - game.start_time
    remaining = int(game.duration - elapsed)
    
    if remaining <= 0:
        game.start_time = 0
        return {"running": False, "time": 0, "roundOver": True}
    return {"running": True, "time": remaining, "roundOver": False}

@app.get("/words")
async def get_words(room: str = Query(...), db: Session = Depends(get_db)):
    game = get_room(room)
    
    db_words = db.query(models.Word).all()
    default_pool = [w.word for w in db_words] if db_words else ["apple", "banana", "cat"]
    
    options = []
    
    while len(options) < 3:
        # 70% chance to prioritize custom words, assuming we actually have some available
        if game and game.custom_words and random.random() < 0.70:
            idx = random.randrange(len(game.custom_words))
            word = game.custom_words.pop(idx)
            options.append(word)
        else:
            if default_pool:
                idx = random.randrange(len(default_pool))
                word = default_pool.pop(idx)
                options.append(word)
            elif game and game.custom_words:
                idx = random.randrange(len(game.custom_words))
                word = game.custom_words.pop(idx)
                options.append(word)
            else:
                options.append("mystery" + str(len(options)))
                
    return PlainTextResponse(",".join(options))

@app.post("/NewServlet")
async def signup(value1: str = Form(...), value2: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.username == value1).first()
    if user:
        return RedirectResponse(url=f"/new.html?msg=username already exists", status_code=303)
    
    new_user = models.User(username=value1, password=value2)
    db.add(new_user)
    db.commit()
    return RedirectResponse(url=f"/home.html?username={value1}", status_code=303)

@app.post("/NewerServlet")
async def login(value1: str = Form(...), value2: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.username == value1).first()
    if not user:
        return RedirectResponse(url=f"/newer.html?msg=invalid username", status_code=303)
    if user.password != value2:
        return RedirectResponse(url=f"/newer.html?msg=invalid password", status_code=303)
    return RedirectResponse(url=f"/home.html?username={value1}", status_code=303)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
