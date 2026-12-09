import asyncio
import random

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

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


@app.post("/create_room")
async def create_room():
    room_code = str(random.randint(1000, 9999))

    while room_code in rooms:
        room_code = str(random.randint(1000, 9999))

    rooms[room_code] = {
        "players": {},
        "host": None,
        "questions": random.sample(questions, len(questions)),
        "current_question": 0,
        "scores": {},
        "answered": set(),
        "started": False,
        "advancing": False,
        "question_task": None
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
        "scores": room["scores"]
    }

    for player in list(room["players"].values()):
        await safe_send(player, message)


@app.websocket("/ws/{room_code}/{player_name}")
async def websocket_endpoint(websocket: WebSocket, room_code: str, player_name: str):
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

    room["players"][player_name] = websocket
    room["scores"].setdefault(player_name, 0)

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

    except WebSocketDisconnect:
        pass

    finally:
        if room_code in rooms:
            room = rooms[room_code]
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

    await safe_send(room["players"][player_name], {
        "type": "answer_result",
        "correct": correct,
        "correct_answer": question["answer"],
        "score": room["scores"][player_name]
    })

    await broadcast_players(room_code)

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

    ranking = sorted(
        room["scores"].items(),
        key=lambda item: item[1],
        reverse=True
    )

    message = {
        "type": "game_over",
        "ranking": [
            {"player": name, "score": score}
            for name, score in ranking
        ]
    }

    for player in list(room["players"].values()):
        await safe_send(player, message)


# عرض واجهة اللعبة العربية
app.mount(
    "/",
    StaticFiles(directory="client", html=True),
    name="client"
)