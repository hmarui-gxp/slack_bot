from slack_bolt import App
from slack_bolt.adapter.flask import SlackRequestHandler
from flask import Flask, request
import os

NUMBER_EMOJI = [
    ":one:", ":two:", ":three:", ":four:", ":five:",
    ":six:", ":seven:", ":eight:", ":nine:", ":ten:"
]

# Slack App
app = App(
    token=os.environ["SLACK_BOT_TOKEN"],
    signing_secret=os.environ["SLACK_SIGNING_SECRET"]
)

flask_app = Flask(__name__)
handler = SlackRequestHandler(app)

VOTES_BY_CHANNEL = {}

THREADS_BY_CHANNEL = {}

def add_reactions(client, channel_id, message_ts, count):
    for i in range(count):
        client.reactions_add(
            channel=channel_id,
            timestamp=message_ts,
            name=NUMBER_EMOJI[i].strip(":")
        )

# Slash Command
@app.command("/thread_create")
def thread_create(ack, body, client):
    ack()

    channel_id = body["channel_id"]
    raw_text = body.get("text", "")
    names = [s.strip() for s in raw_text.split(",") if s.strip()]

    if not names:
        client.chat_postEphemeral(
            channel=channel_id,
            user=body["user_id"],
            text="例: `/thread_create チームA, チームB`"
        )
        return

    THREADS_BY_CHANNEL[channel_id] = []

    for name in names:
        res = client.chat_postMessage(
            channel=channel_id,
            text=f"🧵 スレッド: {name}"
        )

        THREADS_BY_CHANNEL[channel_id].append({
            "name": name,
            "ts": res["ts"]
        })

    client.chat_postEphemeral(
        channel=channel_id,
        user=body["user_id"],
        text="スレッドを作成しました。このスレッドを使い回します。"
    )

# =========================
# 投票を作って各スレッドに流す
# =========================
@app.command("/vote_start")
def vote_start(ack, body, client):
    
    ack()

    channel_id = body["channel_id"]
    VOTES_BY_CHANNEL[channel_id] = []
    raw_text = body.get("text", "")

    if channel_id not in THREADS_BY_CHANNEL:
        client.chat_postEphemeral(
            channel=channel_id,
            user=body["user_id"],
            text="先に `/thread_create` でスレッドを作成してください。"
        )
        return

    if "|" not in raw_text:
        client.chat_postEphemeral(
            channel=channel_id,
            user=body["user_id"],
            text="例: `/vote_start 今日のランチは？ | カレー, ラーメン`"
        )
        return

    question, choices_raw = raw_text.split("|", 1)
    question = question.strip()
    choices = [c.strip() for c in choices_raw.split(",") if c.strip()]

    if not question or not choices or len(choices) > 10:
        return

    lines = ["【投票】", question, ""]
    for i, choice in enumerate(choices):
        lines.append(f"{NUMBER_EMOJI[i]} {choice}")

    vote_text = "\n".join(lines)

    # チャンネルにも投稿（任意）
    client.chat_postEphemeral(
        channel=channel_id,
        user=body["user_id"],
        text=vote_text
    )
    


    # ★ 既存スレッドに流す
    for thread in THREADS_BY_CHANNEL[channel_id]:
        res_thread = client.chat_postMessage(
            channel=channel_id,
            thread_ts=thread["ts"],
            text=vote_text
        )
        VOTES_BY_CHANNEL[channel_id].append({
            "channel": channel_id,
            "ts": res_thread["ts"]
        })
        add_reactions(
            client,
            channel_id,
            res_thread["ts"],
            len(choices)
        )

@app.command("/vote_close")
def vote_close(ack, body, client):
    ack()

    channel_id = body["channel_id"]

    votes = VOTES_BY_CHANNEL.get(channel_id, [])
    threads = THREADS_BY_CHANNEL.get(channel_id, [])

    if not votes or not threads:
        client.chat_postEphemeral(
            channel=channel_id,
            user=body["user_id"],
            text="集計できる投票がありません。"
        )
        return

    # ts → スレッド名 の対応表
    thread_name_by_ts = {
        t["ts"]: t["name"] for t in threads
    }

    result = {}

    for vote in votes:
        res = client.reactions_get(
            channel=channel_id,
            timestamp=vote["ts"]
        )

        reactions = res["message"].get("reactions", [])
        if not reactions:
            continue

        # count == 2 のリアクションを探す
        selected = None
        for r in reactions:
            if r["count"] == 2:
                selected = r["name"]
                break

        if not selected:
            continue

        # この投票メッセージが属するスレッドを特定
        # （スレッド投稿の場合は thread_ts がある）
        thread_ts = res["message"].get("thread_ts")
        if not thread_ts:
            continue

        thread_name = thread_name_by_ts.get(thread_ts, "不明")

        result.setdefault(selected, [])
        result[selected].append(thread_name)

    # 結果表示
    lines = ["【集計結果】"]
    for reaction, names in result.items():
        lines.append(f":{reaction}: " + ", ".join(names))

    if len(lines) == 1:
        lines.append("有効な投票がありませんでした。")

    client.chat_postEphemeral(
        channel=channel_id,
        user=body["user_id"],
        text="\n".join(lines)
    )

    # 今の問題は終了 → リセット
    VOTES_BY_CHANNEL[channel_id] = []
   

@flask_app.route("/slack/events", methods=["POST"])

def slack_events():
    return handler.handle(request)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 3000))
    flask_app.run(host="0.0.0.0", port=port)