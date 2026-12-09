let socket = null;
let playerName = "";
let roomCode = "";
let timerInterval = null;
let hasAnswered = false;

async function createRoom() {
    playerName = document.getElementById("playerName").value.trim();

    if (!playerName) {
        alert("اكتبي اسمك أولاً");
        return;
    }

    try {
        const response = await fetch("http://127.0.0.1:8000/create_room", {
            method: "POST"
        });

        const data = await response.json();

        document.getElementById("roomCode").value = data.room_code;
        joinRoom();
    } catch (error) {
        alert("تعذر الاتصال بالسيرفر. تأكدي أنه يعمل.");
    }
}


function joinRoom() {
    playerName = document.getElementById("playerName").value.trim();
    roomCode = document.getElementById("roomCode").value.trim();

    if (!playerName || !roomCode) {
        alert("اكتبي اسم اللاعب ورمز الغرفة");
        return;
    }

    if (socket) {
        socket.close();
    }

    socket = new WebSocket(
        `ws://127.0.0.1:8000/ws/${encodeURIComponent(roomCode)}/${encodeURIComponent(playerName)}`
    );

    socket.onopen = function () {
        document.getElementById("game").style.display = "block";
        document.getElementById("displayRoom").textContent = roomCode;
    };

    socket.onmessage = function (event) {
        const data = JSON.parse(event.data);

        if (data.type === "error") {
            alert(data.message);
        }

        else if (data.type === "players") {
            showPlayers(data.players, data.scores);
        }

        else if (data.type === "question") {
            showQuestion(data);
        }

        else if (data.type === "answer_result") {
            showAnswerResult(data);
        }

        else if (data.type === "game_over") {
            clearInterval(timerInterval);
            showLeaderboard(data.ranking);
        }
    };

    socket.onerror = function () {
        alert("حدث خطأ في الاتصال باللعبة");
    };

    socket.onclose = function () {
        clearInterval(timerInterval);
    };
}


function showPlayers(players, scores) {
    const list = document.getElementById("playersList");

    list.innerHTML = "";

    players.forEach(function (player) {
        const li = document.createElement("li");
        li.textContent = `${player} - ${scores[player] || 0} نقطة`;
        list.appendChild(li);
    });
}


function startGame() {
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({
            type: "start"
        }));
    }
}


function showQuestion(data) {
    clearInterval(timerInterval);
    hasAnswered = false;

    document.getElementById("result").textContent = "";
    document.getElementById("leaderboard").innerHTML = "";

    document.getElementById("questionNumber").textContent =
        `السؤال ${data.number} من ${data.total}`;

    document.getElementById("questionText").textContent = data.question;

    const optionsDiv = document.getElementById("options");
    optionsDiv.innerHTML = "";

    data.options.forEach(function (option) {
        const button = document.createElement("button");

        button.textContent = option;
        button.className = "option-button";

        button.onclick = function () {
            sendAnswer(option);
        };

        optionsDiv.appendChild(button);
    });

    startTimer(data.time || 20);
}


function startTimer(seconds) {
    clearInterval(timerInterval);

    let remaining = seconds;

    document.getElementById("timer").textContent =
        `الوقت المتبقي: ${remaining} ثانية`;

    timerInterval = setInterval(function () {
        remaining--;

        document.getElementById("timer").textContent =
            `الوقت المتبقي: ${remaining} ثانية`;

        if (remaining <= 0) {
            clearInterval(timerInterval);
            disableOptions();
            document.getElementById("result").textContent =
                "انتهى الوقت! انتظري السؤال التالي.";
        }
    }, 1000);
}


function sendAnswer(answer) {
    if (!socket || socket.readyState !== WebSocket.OPEN || hasAnswered) {
        return;
    }

    hasAnswered = true;
    clearInterval(timerInterval);
    disableOptions();

    socket.send(JSON.stringify({
        type: "answer",
        answer: answer
    }));
}


function disableOptions() {
    const buttons = document.querySelectorAll("#options button");

    buttons.forEach(function (button) {
        button.disabled = true;
    });
}

function showAnswerResult(data) {
    const result = document.getElementById("result");

    if (data.correct) {
        result.textContent = "إجابة صحيحة! أحسنتِ 🎉";
        result.style.color = "#16a34a";
    } else {
        result.textContent =
            `إجابة غير صحيحة ❌ الإجابة الصحيحة هي: ${data.correct_answer}`;
        result.style.color = "#dc2626";
    }

    document.getElementById("score").textContent =
        `نقاطك: ${data.score}`;
}


function showLeaderboard(ranking) {
    const leaderboard = document.getElementById("leaderboard");

    leaderboard.innerHTML = "<h3>🏆 النتائج النهائية</h3>";

    ranking.forEach(function (item, index) {
        const row = document.createElement("p");

        row.textContent =
            `${index + 1}. ${item.player} — ${item.score} نقطة`;

        leaderboard.appendChild(row);
    });
}