
import asyncio
import random

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from server.questions import questions


app = FastAPI(title="لعبة تحدي المعلومات")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

rooms = {}
QUESTION_TIME = 20


class RoomSettings(BaseModel):
    category: str = "الكل"
    difficulty: str = "الكل"
    question_count: int = 10


def select_questions(category, difficulty, count):
    selected = questions

    if category != "الكل":
        selected = [
            q for q in selected
            if q.get("category") == category
        ]

    if difficulty != "الكل":
        selected = [
            q for q in selected
            if q.get("difficulty") == difficulty
        ]

    if not selected:
        return []

    count = max(1, min(count, len(selected)))

    return random.sample(selected, count)


def make_ranking(room):
    players = list(room["scores"].keys())

    players.sort(
        key=lambda name: room["scores"][name],
        reverse=True
    )

    ranking = []
    previous_score = None
    current_rank = 0

    for index, name in enumerate(players):
        score = room["scores"][name]

        if score != previous_score:
            current_rank = index + 1

        ranking.append({
            "player": name,
            "score": score,
            "correct_answers": room["correct_answers"].get(name, 0),
            "rank": current_rank
        })

        previous_score = score

    return ranking


def reset_round(room):
    room["current_question"] = 0
    room["answered"] = set()
    room["started"] = False
    room["advancing"] = False

    room["scores"] = {
        name: 0 for name in room["players"]
    }

    room["correct_answers"] = {
        name: 0 for name in room["players"]
    }

    room["fastest_correct"] = None
    room["first_correct"] = None
    room["round_started_at"] = None


@app.post("/create_room")
async def create_room(settings: RoomSettings = RoomSettings()):

    room_code = str(random.randint(1000, 9999))

    while room_code in rooms:
        room_code = str(random.randint(1000, 9999))

    selected_questions = select_questions(
        settings.category,
        settings.difficulty,
        settings.question_count
    )

    if not selected_questions:
        return {"error": "لا توجد أسئلة بهذا الاختيار"}

    rooms[room_code] = {
        "players": {},
        "host": None,
        "questions": selected_questions,
        "category": settings.category,
        "difficulty": settings.difficulty,
        "question_count": len(selected_questions),
        "current_question": 0,
        "scores": {},
        "correct_answers": {},
        "answered": set(),
        "started": False,
        "advancing": False,
        "question_task": None,
        "fastest_correct": None,
        "first_correct": None,
        "round_started_at": None,
        "round_number": 1,
        "history": []
    }

    return {"room_code": room_code}


async def safe_send(websocket, message):
    try:
        await websocket.send_json(message)
    except Exception:
        pass


async def broadcast_players(room_code):

    if room_code not in rooms:
        return

    room = rooms[room_code]

    message = {
        "type": "players",
        "players": list(room["players"].keys()),
        "scores": room["scores"],
        "correct_answers": room["correct_answers"],
        "host": room["host"]
    }

    for player in list(room["players"].values()):
        await safe_send(player, message)


async def broadcast_leaderboard(room_code):

    if room_code not in rooms:
        return

    room = rooms[room_code]

    message = {
        "type": "live_leaderboard",
        "ranking": make_ranking(room)
    }

    for player in list(room["players"].values()):
        await safe_send(player, message)


@app.websocket("/ws/{room_code}/{player_name}")
async def websocket_endpoint(
    websocket: WebSocket,
    room_code: str,
    player_name: str
):

    await websocket.accept()

    if room_code not in rooms:
        await safe_send(websocket, {
            "type": "error",
            "message": "الغرفة غير موجودة"
        })
        await websocket.close()
        return

    room = rooms[room_code]

    if player_name in room["players"]:
        await safe_send(websocket, {
            "type": "error",
            "message": "اسم اللاعب مستخدم بالفعل"
        })
        await websocket.close()
        return

    if room["started"]:
        await safe_send(websocket, {
            "type": "error",
            "message": "اللعبة بدأت بالفعل"
        })
        await websocket.close()
        return

    room["players"][player_name] = websocket
    room["scores"].setdefault(player_name, 0)
    room["correct_answers"].setdefault(player_name, 0)

    if room["host"] is None:
        room["host"] = player_name

    await broadcast_players(room_code)

    try:
        while True:

            data = await websocket.receive_json()
            message_type = data.get("type")

            if message_type == "start":

                if player_name != room["host"]:
                    await safe_send(websocket, {
                        "type": "error",
                        "message": "فقط منشئ الغرفة يمكنه بدء اللعبة"
                    })
                    continue

                if not room["started"]:
                    room["started"] = True
                    room["current_question"] = 0
                    await send_question(room_code)

            elif message_type == "answer":

                await check_answer(
                    room_code,
                    player_name,
                    data.get("answer")
                )

            elif message_type == "next_harder":

                if player_name != room["host"]:
                    await safe_send(websocket, {
                        "type": "error",
                        "message": "فقط منشئ الغرفة يمكنه بدء المرحلة الأصعب"
                    })
                    continue

                await start_new_round(room_code, True)

            elif message_type == "replay":

                if player_name != room["host"]:
                    await safe_send(websocket, {
                        "type": "error",
                        "message": "فقط منشئ الغرفة يمكنه إعادة اللعب"
                    })
                    continue

                await start_new_round(room_code, False)

    except WebSocketDisconnect:
        pass

    finally:

        if room_code in rooms:

            room = rooms[room_code]

            if room["players"].get(player_name) is websocket:
                room["players"].pop(player_name, None)

            if room["host"] == player_name:
                room["host"] = next(iter(room["players"]), None)

            if not room["players"]:

                task = room.get("question_task")

                if task and not task.done():
                    task.cancel()

                del rooms[room_code]

            else:
                await broadcast_players(room_code)


async def start_new_round(room_code, harder):

    if room_code not in rooms:
        return

    room = rooms[room_code]

    if room["started"]:
        return

    new_difficulty = room["difficulty"]

    if harder:

        levels = {
            "الكل": "medium",
            "easy": "medium",
            "medium": "hard",
            "hard": None
        }

        new_difficulty = levels.get(room["difficulty"])

        if new_difficulty is None:
            for player in room["players"].values():
                await safe_send(player, {
                    "type": "error",
                    "message": "وصلتم إلى أعلى مستوى صعوبة!"
                })
            return

    new_questions = select_questions(
        room["category"],
        new_difficulty,
        room["question_count"]
    )

    if not new_questions:
        for player in room["players"].values():
            await safe_send(player, {
                "type": "error",
                "message": "لا توجد أسئلة كافية لهذا المستوى"
            })
        return

    room["history"].append({
        "round": room["round_number"],
        "difficulty": room["difficulty"],
        "ranking": make_ranking(room)
    })

    task = room.get("question_task")

    if task and not task.done():
        task.cancel()

    room["difficulty"] = new_difficulty
    room["questions"] = new_questions
    room["question_count"] = len(new_questions)
    room["round_number"] += 1

    reset_round(room)

    for player in room["players"].values():
        await safe_send(player, {
            "type": "new_round",
            "round": room["round_number"],
            "difficulty": room["difficulty"],
            "question_count": room["question_count"]
        })

    await broadcast_players(room_code)


async def send_question(room_code):

    if room_code not in rooms:
        return

    room = rooms[room_code]
    index = room["current_question"]

    if index >= len(room["questions"]):
        await finish_game(room_code)
        return

    room["answered"] = set()
    room["advancing"] = False
    room["first_correct"] = None
    room["round_started_at"] = asyncio.get_running_loop().time()

    question = room["questions"][index]

    message = {
        "type": "question",
        "number": index + 1,
        "total": len(room["questions"]),
        "question": question["question"],
        "options": question["options"],
        "time": QUESTION_TIME
    }

    for player in list(room["players"].values()):
        await safe_send(player, message)

    old_task = room.get("question_task")

    if (
        old_task
        and old_task is not asyncio.current_task()
        and not old_task.done()
    ):
        old_task.cancel()

    room["question_task"] = asyncio.create_task(
        question_timer(room_code, index)
    )


async def question_timer(room_code, question_index):

    try:
        await asyncio.sleep(QUESTION_TIME)

        if room_code not in rooms:
            return

        room = rooms[room_code]

        if (
            room["started"]
            and room["current_question"] == question_index
            and not room["advancing"]
        ):
            await advance_question(room_code)

    except asyncio.CancelledError:
        pass


async def check_answer(room_code, player_name, answer):

    if room_code not in rooms:
        return

    room = rooms[room_code]

    if not room["started"] or room["advancing"]:
        return

    if player_name not in room["players"]:
        return

    if player_name in room["answered"]:
        return

    index = room["current_question"]

    if index >= len(room["questions"]):
        return

    room["answered"].add(player_name)

    question = room["questions"][index]
    correct = answer == question["answer"]

    if correct:

        room["scores"][player_name] += 10
        room["correct_answers"][player_name] += 1

        elapsed = (
            asyncio.get_running_loop().time()
            - room["round_started_at"]
        )

        fastest = room["fastest_correct"]

        if fastest is None or elapsed < fastest["time"]:
            room["fastest_correct"] = {
                "player": player_name,
                "time": elapsed
            }

        if room["first_correct"] is None:

            room["first_correct"] = player_name

            first_message = {
                "type": "first_correct",
                "player": player_name
            }

            for player in list(room["players"].values()):
                await safe_send(player, first_message)

    await safe_send(room["players"][player_name], {
        "type": "answer_result",
        "correct": correct,
        "correct_answer": question["answer"],
        "score": room["scores"][player_name],
        "correct_answers": room["correct_answers"][player_name]
    })

    await broadcast_players(room_code)
    await broadcast_leaderboard(room_code)

    if set(room["players"].keys()).issubset(room["answered"]):
        await advance_question(room_code)


async def advance_question(room_code):

    if room_code not in rooms:
        return

    room = rooms[room_code]

    if room["advancing"]:
        return

    room["advancing"] = True

    task = room.get("question_task")

    if (
        task
        and task is not asyncio.current_task()
        and not task.done()
    ):
        task.cancel()

    await asyncio.sleep(2)

    if room_code not in rooms:
        return

    room = rooms[room_code]
    room["current_question"] += 1

    await send_question(room_code)


async def finish_game(room_code):

    if room_code not in rooms:
        return

    room = rooms[room_code]
    room["started"] = False

    task = room.get("question_task")

    if (
        task
        and task is not asyncio.current_task()
        and not task.done()
    ):
        task.cancel()

    ranking = make_ranking(room)

    message = {
        "type": "game_over",
        "ranking": ranking,
        "fastest_correct": room["fastest_correct"],
        "round": room["round_number"],
        "difficulty": room["difficulty"]
    }

    for player in list(room["players"].values()):
        await safe_send(player, message)


app.mount(
    "/",
    StaticFiles(directory="client", html=True),
    name="client"
)
