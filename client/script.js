
let socket = null;
let playerName = "";
let roomCode = "";
let timerInterval = null;
let hasAnswered = false;
let isHost = false;
let currentDifficulty = "الكل";

// إنشاء غرفة جديدة
async function createRoom() {
    const button = document.getElementById("createRoomButton");

    playerName = document.getElementById("playerName").value.trim();

    if (!playerName) {
        alert("اكتبي اسمك أولاً");
        return;
    }

    const category = document.getElementById("category").value;
    const difficulty = document.getElementById("difficulty").value;
    const questionCount = Number(document.getElementById("questionCount").value);

    currentDifficulty = difficulty;

    if (button) {
        button.disabled = true;
        button.textContent = "جاري إنشاء الغرفة...";
    }

    try {
        const response = await fetch("/create_room", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                category: category,
                difficulty: difficulty,
                question_count: questionCount
            })
        });

        const data = await response.json();

        if (!response.ok || data.error) {
            alert(data.error || "تعذر إنشاء الغرفة");
            return;
        }

        document.getElementById("roomCode").value = data.room_code;
        joinRoom();

    } catch (error) {
        alert("تعذر الاتصال بالسيرفر. تأكدي أنه يعمل.");
    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = "إنشاء غرفة جديدة";
        }
    }
}


// الدخول إلى الغرفة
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

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";

    const connection = new WebSocket(
        `${protocol}//${window.location.host}/ws/${encodeURIComponent(roomCode)}/${encodeURIComponent(playerName)}`
    );

    socket = connection;

    connection.onopen = function () {
        document.getElementById("entryScreen").style.display = "none";
        document.getElementById("game").style.display = "block";
        document.getElementById("quizScreen").style.display = "none";
        document.getElementById("resultsScreen").style.display = "none";

        document.getElementById("displayRoom").textContent = roomCode;
    };

    connection.onmessage = function (event) {
        const data = JSON.parse(event.data);

        if (data.type === "error") {
            alert(data.message);

            document.getElementById("harderButton").disabled = false;
            document.getElementById("replayButton").disabled = false;
        }

        else if (data.type === "players") {
            isHost = data.host === playerName;
            showPlayers(data.players, data.scores, data.correct_answers);
        }

        else if (data.type === "question") {
            showQuestion(data);
        }

        else if (data.type === "first_correct") {
            showFirstCorrect(data);
        }

        else if (data.type === "answer_result") {
            showAnswerResult(data);
        }

        else if (data.type === "live_leaderboard") {
            showLiveLeaderboard(data.ranking);
        }

        else if (data.type === "game_over") {
            clearInterval(timerInterval);
            showResults(data);
        }

        else if (data.type === "new_round") {
            currentDifficulty = data.difficulty;

            document.getElementById("resultsScreen").style.display = "none";
            document.getElementById("quizScreen").style.display = "none";
            document.getElementById("game").style.display = "block";

            document.getElementById("startButton").style.display =
                isHost ? "block" : "none";

            document.getElementById("startButton").textContent =
                "🚀 ابدأ المرحلة الجديدة";

            document.getElementById("harderButton").disabled = false;
            document.getElementById("replayButton").disabled = false;

            if (isHost) {
                startGame();
            }
        }
    };

    connection.onerror = function () {
        alert("حدث خطأ في الاتصال باللعبة");
    };

    connection.onclose = function () {
        clearInterval(timerInterval);

        if (socket === connection) {
            document.getElementById("entryScreen").style.display = "block";
            document.getElementById("game").style.display = "none";
            document.getElementById("quizScreen").style.display = "none";
            document.getElementById("resultsScreen").style.display = "none";
        }
    };
}


// عرض اللاعبين
function showPlayers(players, scores, correctAnswers) {
    const list = document.getElementById("playersList");

    list.innerHTML = "";

    players.forEach(function (player) {
        const li = document.createElement("li");

        li.textContent = player;

        if (player === playerName) {
            li.textContent += " (أنتِ)";
        }

        if (player === playerName && isHost) {
            li.textContent += " 👑";
        }

        list.appendChild(li);
    });

    document.getElementById("startButton").style.display =
        isHost ? "block" : "none";
}


// بدء اللعبة
function startGame() {
    if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({
            type: "start"
        }));
    }
}


// عرض السؤال
function showQuestion(data) {
    clearInterval(timerInterval);
    hasAnswered = false;

    document.getElementById("game").style.display = "none";
    document.getElementById("resultsScreen").style.display = "none";
    document.getElementById("quizScreen").style.display = "block";

    document.getElementById("result").textContent = "";

    const announcement = document.getElementById("firstCorrectAnnouncement");

    announcement.textContent = "";
    announcement.style.display = "none";

    const leaderboard = document.getElementById("leaderboard");

    if (leaderboard) {
        leaderboard.innerHTML = "";
        leaderboard.style.display = "none";
    }

    document.getElementById("questionNumber").textContent =
        `السؤال ${data.number} من ${data.total}`;

    document.getElementById("questionText").textContent =
        data.question;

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


// عرض أول إجابة صحيحة
function showFirstCorrect(data) {
    const announcement = document.getElementById("firstCorrectAnnouncement");

    announcement.textContent =
        `⚡ أسرع لاعب بإجابة صحيحة: ${data.player} 🎉`;

    announcement.style.display = "block";
}


// مؤقت السؤال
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


// إرسال الإجابة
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


// تعطيل أزرار الإجابات
function disableOptions() {
    const buttons = document.querySelectorAll("#options button");

    buttons.forEach(function (button) {
        button.disabled = true;
    });
}


// عرض نتيجة الإجابة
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
}


// إخفاء الترتيب المباشر أثناء اللعب
function showLiveLeaderboard(ranking) {
    const leaderboard = document.getElementById("leaderboard");

    if (leaderboard) {
        leaderboard.innerHTML = "";
        leaderboard.style.display = "none";
    }
}


// عرض النتائج النهائية
function showResults(data) {
    document.getElementById("entryScreen").style.display = "none";
    document.getElementById("game").style.display = "none";
    document.getElementById("quizScreen").style.display = "none";
    document.getElementById("resultsScreen").style.display = "block";

    const ranking = data.ranking || [];
    const finalRanking = document.getElementById("finalRanking");

    finalRanking.innerHTML = "";

    document.getElementById("roundInfo").textContent =
        `نتائج المرحلة ${data.round} - ${getDifficultyName(data.difficulty)}`;

    const winners = ranking.filter(function (item) {
        return item.rank === 1;
    });

    const winnerTitle = document.getElementById("winnerTitle");
    const winnerMessage = document.getElementById("winnerMessage");

    if (winners.length === 1) {
        winnerTitle.textContent = "🏆 مبروك للفائز! 🎉";
        winnerMessage.textContent =
            `🎊 ${winners[0].player} حقق المركز الأول! 🎊`;
    } else if (winners.length > 1) {
        winnerTitle.textContent = "🏆 تعادل في المركز الأول!";
        winnerMessage.textContent =
            `👏 تعادل اللاعبون: ${winners.map(item => item.player).join(" و ")}`;
    } else {
        winnerTitle.textContent = "🏆 النتائج النهائية";
        winnerMessage.textContent = "شكراً لمشاركتكم!";
    }

    ranking.forEach(function (item) {
        const row = document.createElement("div");
        row.className = "ranking-row";

        let medal = "";

        if (item.rank === 1) {
            medal = "🥇";
            row.classList.add("first-place");
        } else if (item.rank === 2) {
            medal = "🥈";
        } else if (item.rank === 3) {
            medal = "🥉";
        }

        const rankText = item.rank === 1 && winners.length > 1
            ? "المركز الأول - تعادل"
            : `المركز ${item.rank}`;

        const name = document.createElement("h3");
        name.textContent = `${medal} ${rankText}: ${item.player}`;

        const details = document.createElement("p");
        details.textContent =
            `${item.score} نقطة | ${item.correct_answers} إجابة صحيحة`;

        row.appendChild(name);
        row.appendChild(details);

        finalRanking.appendChild(row);
    });

    const fastestPlayer = document.getElementById("fastestPlayer");

    if (data.fastest_correct) {
        fastestPlayer.textContent =
            `⚡ أسرع إجابة صحيحة في الجولة: ${data.fastest_correct.player}`;
    } else {
        fastestPlayer.textContent = "لم تُسجل إجابة صحيحة في هذه المرحلة.";
    }

    const hostMessage = document.getElementById("hostMessage");

    if (isHost) {
        hostMessage.textContent =
            "يمكنك اختيار المرحلة التالية أو إعادة اللعب.";
    } else {
        hostMessage.textContent =
            "انتظري منشئ الغرفة ليبدأ الجولة الجديدة.";
    }

    document.getElementById("harderButton").style.display =
        isHost && data.difficulty !== "hard" ? "block" : "none";

    document.getElementById("replayButton").style.display =
        isHost ? "block" : "none";

    document.getElementById("harderButton").disabled = false;
    document.getElementById("replayButton").disabled = false;
}


// اسم مستوى الصعوبة بالعربي
function getDifficultyName(difficulty) {
    const names = {
        "الكل": "جميع المستويات",
        "easy": "سهل",
        "medium": "متوسط",
        "hard": "صعب"
    };

    return names[difficulty] || difficulty;
}


// الانتقال إلى مرحلة أصعب
function nextHarder() {
    if (!socket || socket.readyState !== WebSocket.OPEN || !isHost) {
        return;
    }

    document.getElementById("harderButton").disabled = true;

    socket.send(JSON.stringify({
        type: "next_harder"
    }));
}


// إعادة اللعب
function replayGame() {
    if (!socket || socket.readyState !== WebSocket.OPEN || !isHost) {
        return;
    }

    document.getElementById("replayButton").disabled = true;

    socket.send(JSON.stringify({
        type: "replay"
    }));
}
