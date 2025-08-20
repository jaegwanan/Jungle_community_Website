from datetime import datetime
import sys
from bson import ObjectId
from flask import Flask, abort, jsonify, make_response, render_template, request, redirect, url_for, session, flash
from pymongo import MongoClient ,ReturnDocument
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import os
from dotenv import load_dotenv   

load_dotenv()  

MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27017")
DB_NAME     = os.getenv("DB_NAME", "JungleTime")
COLL_USER   = os.getenv("COLLECTION_USERINFO", "userInfo")
COLL_POST   = os.getenv("COLLECTION_POSTINFO", "postInfo")
COLL_LIKE  = os.getenv("COLLECTION_LIKE", "likes")
COLL_COMMENT   = os.getenv("COLLECTION_COMMENT", "comments")


client = MongoClient(MONGODB_URI)
db = client[DB_NAME]
users = db[COLL_USER]
posts = db[COLL_POST] 
comments =db[COLL_COMMENT]
likes =db[COLL_LIKE]


app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY") ## 세션 키

@app.route('/')  ## 로그인 하면(제일 기본으로 나오는 화면)
def home():
    return render_template('login.html')

@app.route('/main')  ## 메인 페이지(사이트의 홈화면에 해당)
def main():
    return render_template('main.html')

@app.route('/main/mypage')
def mypage():
    return render_template('mypage.html')

@app.route('/<cat>/new')  ## 게시글 작성 화면
def new_post(cat):
    cat = (cat or '').lower()
    if cat not in ('daily','study','qna','meal'):
        abort(404)
    return render_template('upload_post.html', category=cat)  ## 게시글을 작성할 떄 어디서 작성하는지 구분(학습, 일상, 밥, Q&A)

@app.route('/main/<cat>')  ## 분류별 게시글 목록 화면(학습, 일상, 밥, Q&A)
def main_category(cat):
    cat = (cat or '').lower()
    if cat not in ('daily','study','qna','meal'):
        abort(404)
    return render_template('post_board.html', category=cat)


@app.route("/post/<post_id>")
def view_post(post_id):
    return render_template("post.html", post_id=post_id)


## 게시글 작성
@app.route('/api/posts', methods=['POST'])
def create_post():
    if "userId" not in session:
        return jsonify({"ok": False, "error": "로그인이 필요합니다."}), 401   ## 세션 키 없이 접근 불가

    data = request.get_json() or {}      
    title    = (data.get("title") or "").strip()
    content  = (data.get("content") or "").strip()
    category = (data.get("category") or "daily").strip().lower()
    images   = (data.get("images") or [])[:10]
    tags     = (data.get("tags") or [])[:10]

    if not title or not content:
        return jsonify({"ok": False, "error": "제목과 내용을 입력해 주세요."}), 400  ## 제목과 내용은 필수

    doc = {
        "category": category,
        "title": title,
        "content": content,
        "images": images,
        "tags": tags,
        "authorUserId": session["uid"],
        "authorName": session.get("userName"),
        "authorClass": session.get("userClass"),
        "createdAt": datetime.utcnow(),
        "updatedAt": datetime.utcnow(),
        "likeCount": 0,
        "commentCount": 0,
        "isDeleted": False,
    }
    res = posts.insert_one(doc)  ## 데이터베이스 post 컬렉션에 삽입
    return jsonify({"ok": True, "postId": str(res.inserted_id)})


######################################################################
## 게시글 불러오기기(게시글 목록으로)
@app.get('/api/posts')
def list_posts():
    category = (request.args.get('category') or 'daily').lower()
    limit = int(request.args.get('limit', 20))
    skip  = int(request.args.get('skip', 0))
    q     = (request.args.get('q') or '').strip()
    sort  = (request.args.get('sort') or 'createdAt_desc')

    # 1) isDeleted: True만 제외
    query = {"category": category, "isDeleted": {"$ne": True}}
    if q:
        query["$or"] = [
            {"title":   {"$regex": q, "$options": "i"}},
            {"content": {"$regex": q, "$options": "i"}},
        ]

    sort_map = {
        "createdAt_desc": [("createdAt",-1)],
        "createdAt_asc":  [("createdAt", 1)],
        "likeCount_desc": [("likeCount",-1), ("createdAt",-1)],
    }
    cur = posts.find(query).sort(sort_map.get(sort, [("createdAt",-1)])).skip(skip).limit(limit)

    from datetime import datetime as _dt
    def _to_iso(dt):
        if isinstance(dt, _dt):
            return dt.isoformat()
        return str(dt) if dt is not None else None

    items = []
    for d in cur:
        items.append({
            "postId": str(d["_id"]),
            "title": d.get("title",""),
            "content": d.get("content",""),
            "tags": d.get("tags",[]),         
            "images": d.get("images",[]),      
            "likeCount": d.get("likeCount",0),
            "authorUserId": d.get("authorUserId"),
            "authorName": d.get("authorName"),
            "createdAt": _to_iso(d.get("createdAt")),
            "updatedAt": _to_iso(d.get("updatedAt")),
        })
    return jsonify({"ok": True, "items": items})

###################################################################################



## 게시글 정보 불러오기기
def objid(s: str):
    try: return ObjectId(s)
    except Exception: return None

# --- 교체: serialize_post ---
def serialize_post(doc, uid=None):
    if not doc: return None
    liked = False
    if uid:
        liked = likes.find_one({"postId": doc["_id"], "userId": ObjectId(uid)}) is not None

    # authorId 정규화 (authorUserId/authorId 둘 다 지원)
    _aid = doc.get("authorId")
    if not _aid:
        _aid = doc.get("authorUserId")
    try:
        _aid = str(_aid)
    except Exception:
        _aid = None

    return {
        "id": str(doc["_id"]),
        "category": doc.get("category"),
        "title": doc.get("title"),
        "content": doc.get("content"),
        "images": doc.get("images", []),
        "tags": doc.get("tags", []),
        "authorId": _aid,
        "authorName": doc.get("authorName"),
        "likeCount": doc.get("likeCount", 0),
        "commentCount": doc.get("commentCount", 0),
        "views": doc.get("views", 0),
        "createdAt": doc.get("createdAt").isoformat() if doc.get("createdAt") else None,
        "updatedAt": doc.get("updatedAt").isoformat() if doc.get("updatedAt") else None,
        "liked": liked,
    }


## 게시글 열람
@app.route("/api/posts/<post_id>", methods=["GET"])
def get_post_detail(post_id):
    oid = objid(post_id)
    if not oid:
        return jsonify({"error": "잘못된 게시글 ID"}), 400

    # 조회수 1 증가 + 문서 반환
    doc = posts.find_one_and_update(
        {"_id": oid},
        {"$inc": {"views": 1}},
        return_document=True  # AFTER
    )
    if not doc:
        return jsonify({"error": "게시글을 찾을 수 없습니다."}), 404
    uid = session.get('uid')
    data = serialize_post(doc, uid)
    return jsonify({"ok": True, "item": data})



##게시글 수정
@app.put("/api/posts/<post_id>")
def update_post(post_id):
    if "uid" not in session:
        return jsonify({"ok": False, "error": "로그인이 필요합니다."}), 401

    oid = objid(post_id)
    if not oid:
        return jsonify({"ok": False, "error": "잘못된 게시글 ID"}), 400

    doc = posts.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not doc:
        return jsonify({"ok": False, "error": "게시글을 찾을 수 없습니다."}), 404

    # 소유자 확인 (authorUserId / authorId 모두 지원)
    owner_raw = doc.get("authorUserId") or doc.get("authorId")
    owner = str(owner_raw) == session["uid"]
    if not owner:
        return jsonify({"ok": False, "error": "수정 권한이 없습니다."}), 403

    data = request.get_json(silent=True) or {}
    title    = (data.get("title") or "").strip()
    content  = (data.get("content") or "").strip()
    images   = (data.get("images") or [])[:10]
    tags     = (data.get("tags") or [])[:10]

    if not title or not content:
        return jsonify({"ok": False, "error": "제목과 내용을 입력해 주세요."}), 400

    res = posts.find_one_and_update(
        {"_id": oid},
        {"$set": {
            "title": title,
            "content": content,
            "images": images,
            "tags": tags,
            "updatedAt": datetime.utcnow(),
        }},
        return_document=ReturnDocument.AFTER
    )
    return jsonify({"ok": True, "item": serialize_post(res, session.get("uid"))})

@app.delete("/api/posts/<post_id>")
def delete_post(post_id):
    if "uid" not in session:
        return jsonify({"ok": False, "error": "로그인이 필요합니다."}), 401

    oid = objid(post_id)
    if not oid:
        return jsonify({"ok": False, "error": "잘못된 게시글 ID"}), 400

    doc = posts.find_one({"_id": oid, "isDeleted": {"$ne": True}})
    if not doc:
        return jsonify({"ok": False, "error": "게시글을 찾을 수 없습니다."}), 404

    owner_raw = doc.get("authorUserId") or doc.get("authorId")
    owner = str(owner_raw) == session["uid"]
    if not owner:
        return jsonify({"ok": False, "error": "삭제 권한이 없습니다."}), 403

    posts.update_one({"_id": oid}, {"$set": {"isDeleted": True, "updatedAt": datetime.utcnow()}})
    return jsonify({"ok": True, "deleted": True, "category": doc.get("category", "daily")})

########################################################################################################



###########댓글###########################################################
def serialize_comment(doc):
    if not doc: return None
    return {
        "id": str(doc["_id"]),
        "postId": str(doc["postId"]),
        "authorName": doc.get("authorName") or "익명",
        "authorId": str(doc.get("userId")) if doc.get("userId") else None, 
        "content": doc.get("content", ""),
        "createdAt": doc.get("createdAt").isoformat() if doc.get("createdAt") else None,
        "updatedAt": doc.get("updatedAt").isoformat() if doc.get("updatedAt") else None,
    }

# ----- 댓글 목록 -----
@app.get("/api/posts/<post_id>/comments")
def list_comments(post_id):
    try:
        oid = ObjectId(post_id)
    except Exception:
        return jsonify({"ok": False, "error": "잘못된 게시글 ID"}), 400

    # 최신순(또는 오래된순으로 바꾸려면 1)
    cur = comments.find({"postId": oid, "isDeleted": {"$ne": True}}).sort([("createdAt", -1)]).limit(200)
    items = [serialize_comment(c) for c in cur]
    return jsonify({"ok": True, "items": items})

# ----- 댓글 생성 -----
@app.post("/api/posts/<post_id>/comments")
def create_comment(post_id):
    # 로그인 필요
    if "uid" not in session:
        return jsonify({"ok": False, "error": "로그인이 필요합니다."}), 401

    try:
        oid = ObjectId(post_id)
    except Exception:
        return jsonify({"ok": False, "error": "잘못된 게시글 ID"}), 400

    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify({"ok": False, "error": "내용을 입력하세요."}), 400

    now = datetime.utcnow()
    cdoc = {
        "postId": oid,
        "userId": ObjectId(session["uid"]),
        "userLoginId": session.get("userId"),
        "authorName": session.get("userName") or "익명",
        "content": content,
        "createdAt": now,
        "updatedAt": now,
        "isDeleted": False,
    }
    res = comments.insert_one(cdoc)
    # 게시글의 commentCount +1
    posts.update_one({"_id": oid}, {"$inc": {"commentCount": 1}})

    cdoc["_id"] = res.inserted_id
    return jsonify({"ok": True, "item": serialize_comment(cdoc)}), 201

likes.create_index([("postId", 1), ("userId", 1)], unique=True)


##댓글 수정 
@app.put("/api/comments/<comment_id>")
def update_comment(comment_id):
    uid = session.get("uid")
    if not uid:
        return jsonify(ok=False, error="로그인이 필요합니다."), 401

    try:
        cid = ObjectId(comment_id)
    except Exception:
        return jsonify(ok=False, error="잘못된 댓글 ID"), 400

    c = comments.find_one({"_id": cid, "isDeleted": {"$ne": True}})
    if not c:
        return jsonify(ok=False, error="댓글을 찾을 수 없습니다."), 404

    # 소유자 확인
    if str(c.get("userId")) != str(uid):
        return jsonify(ok=False, error="수정 권한이 없습니다."), 403

    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify(ok=False, error="내용을 입력해주세요."), 400

    comments.update_one({"_id": cid}, {"$set": {"content": content, "updatedAt": datetime.utcnow()}})
    c = comments.find_one({"_id": cid})
    return jsonify(ok=True, item=serialize_comment(c))



##댓글 삭제
@app.delete("/api/comments/<comment_id>")
def delete_comment(comment_id):
    uid = session.get("uid")
    if not uid:
        return jsonify(ok=False, error="로그인이 필요합니다."), 401

    try:
        cid = ObjectId(comment_id)
    except Exception:
        return jsonify(ok=False, error="잘못된 댓글 ID"), 400

    c = comments.find_one({"_id": cid, "isDeleted": {"$ne": True}})
    if not c:
        return jsonify(ok=False, error="댓글을 찾을 수 없습니다."), 404

    if str(c.get("userId")) != str(uid):
        return jsonify(ok=False, error="삭제 권한이 없습니다."), 403

    comments.update_one({"_id": cid}, {"$set": {"isDeleted": True, "updatedAt": datetime.utcnow()}})
    posts.update_one({"_id": c["postId"]}, {"$inc": {"commentCount": -1}})
    return jsonify(ok=True, deleted=True, id=str(cid))

###############################################################################################
## 좋아요 기능
@app.post("/api/posts/<post_id>/likes")
def toggle_like(post_id):
    # 로그인 확인
    if "uid" not in session:
        return jsonify({"ok": False, "error": "로그인이 필요합니다."}), 401

    try:
        oid = ObjectId(post_id)
    except Exception:
        return jsonify({"ok": False, "error": "잘못된 게시글 ID"}), 400

    user_oid = ObjectId(session["uid"])

    # 이미 좋아요 했는지 확인
    prev = likes.find_one({"postId": oid, "userId": user_oid})
    if prev:
        # 좋아요 취소
        likes.delete_one({"_id": prev["_id"]})
        doc = posts.find_one_and_update(
            {"_id": oid},
            {"$inc": {"likeCount": -1}},
            return_document=ReturnDocument.AFTER,
        )
        liked = False
    else:
        # 좋아요 추가
        likes.insert_one({
            "postId": oid,
            "userId": user_oid,
            "createdAt": datetime.utcnow(),
        })
        doc = posts.find_one_and_update(
            {"_id": oid},
            {"$inc": {"likeCount": 1}},
            return_document=ReturnDocument.AFTER,
        )
        liked = True

    if not doc:
        return jsonify({"ok": False, "error": "게시글을 찾을 수 없습니다."}), 404

    return jsonify({
        "ok": True,
        "item": {
            "postId": str(doc["_id"]),
            "likeCount": doc.get("likeCount", 0),
            "liked": liked,
        }
    })

################################################################################################

def get_user_by_uid(uid_str: str):
    try:
        return users.find_one({"_id": ObjectId(uid_str)})
    except Exception:
        return None

@app.route('/api/me')
def me():
    uid = session.get("uid")
    if not uid:
        return jsonify({"error": "로그인이 필요합니다."}), 401

    user = get_user_by_uid(uid)
    if not user:
        # 유저가 삭제되었거나 세션이 오래된 경우
        session.pop("user_id", None)
        return jsonify({"error": "세션이 유효하지 않습니다. 다시 로그인 해주세요."}), 401

    name = user.get("name") or user.get("nickname") or user.get("username") or "사용자"

    return jsonify({
        "id": str(user.get("_id", uid)),
        "name": name,
    }), 200

## 이름 변경
@app.route("/api/me/name", methods=["PUT"])
def update_my_name():
    uid = session.get("uid")
    if not uid:
        return jsonify({"error": "로그인이 필요합니다."}), 401

    data = request.get_json(silent=True) or {}
    new_name = (data.get("name") or "").strip()
    if not new_name:
        return jsonify({"error": "이름을 입력하세요."}), 400
    if len(new_name) > 30:
        return jsonify({"error": "이름은 최대 30자까지 가능합니다."}), 400
    
    exists = users.find_one(
    {"name": new_name, "_id": {"$ne": ObjectId(uid)}}
    )

    if exists:
        return jsonify({"error": "중복된 이름입니다. 다른 이름을 사용해주세요"}), 400
    
    # users 컬렉션의 name 필드 업데이트
    res = users.update_one(
        {"_id": ObjectId(uid)},
        {"$set": {"name": new_name, "updated_at": datetime.utcnow()}}
    )
    if res.matched_count == 0:
        return jsonify({"error": "사용자를 찾을 수 없습니다."}), 404

    # 세션에도 즉시 반영
    session["userName"] = new_name

    # 기존 게시글에 표시된 작성자 이름도 일괄 반영하고 싶다면 주석 해제
    uid_obj = ObjectId(uid)

# 게시글의 표시 이름 업데이트 (레거시/현재 스키마 모두 커버)
    posts.update_many(
    {
        "$or": [
            {"authorUserId": session.get("userId")},  # 레거시: 로그인ID 문자열
            {"authorUserId": uid},                    # 현재: uid 문자열
            {"authorUserId": uid_obj},                # 혹시 ObjectId로 저장된 경우
        ]
    },
    {"$set": {"authorName": new_name}}
    )

# 댓글의 표시 이름 업데이트 (현재 스키마는 ObjectId, 혹시 문자열로 들어간 레거시도 함께)
    comments.update_many(
    {
        "$or": [
            {"userId": uid_obj},  # 현재: ObjectId
            {"userId": uid},      # 레거시: 문자열 uid (혹시 모를 데이터)
        ]
    },
    {"$set": {"authorName": new_name}}
    )

    return jsonify({"ok": True, "name": new_name})


## 비밀번호 변경경
@app.route("/api/me/password", methods=["PUT"])
def update_my_password():
    uid = session.get("uid")
    if not uid:
        return jsonify({"error": "로그인이 필요합니다."}), 401

    data = request.get_json(silent=True) or {}
    current_password = (data.get("current_password") or "").strip()
    new_password     = (data.get("new_password") or "").strip()

    if len(new_password) < 8:
        return jsonify({"error": "새 비밀번호는 8자 이상이어야 합니다."}), 400

    user = users.find_one({"_id": ObjectId(uid)})
    if not user:
        return jsonify({"error": "사용자를 찾을 수 없습니다."}), 404

    # 평문 비교(현재 구조 유지). 해시로 바꿀 계획이면 여기만 교체하면 됩니다.
    if user.get("user_pw") != current_password:
        return jsonify({"error": "현재 비밀번호가 일치하지 않습니다."}), 400

    users.update_one(
        {"_id": user["_id"]},
        {"$set": {"user_pw": new_password, "updated_at": datetime.utcnow()}}
    )
    return jsonify({"ok": True})


## 로그인 화면  
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        return render_template('login.html')  # GET은 폼 보여주기

    user_id = (request.form.get("userId") or "").strip()
    user_pw = (request.form.get("userPw") or "").strip()

    # 값 비었을 때도 바로 되돌리기
    if not user_id or not user_pw:
        flash("아이디/비밀번호를 입력하세요.", "error")
        return redirect(url_for("home"))

    user = users.find_one({"user_id": user_id})
    if not user:
        return make_response('<script>alert("아이디가 존재하지 않습니다.");location.href="/login";</script>', 404)

    if user.get("user_pw") != user_pw:
        return make_response('<script>alert("비밀번호가 존재하지 않습니다.");location.href="/login";</script>', 404)
    
    session["uid"] = str(user["_id"])   # ObjectId를 문자열로 저장
    session["userId"] = user["user_id"]  # 로그인 아이디
    session["userName"] = user["name"]
       
    # 성공하면 메인으로
    return redirect(url_for("main"))


## 회원가입 화면
@app.route("/register")
def register():
       return render_template("register.html")


## 회원가입 정보 기입한 내용 데베 저장
@app.route("/api/signup", methods=["POST"])
def signup():
    user_id = request.form.get("userId").strip()
    user_pw = request.form.get("userPw").strip()
    user_name = request.form.get("userName").strip()
    user_class = request.form.get("userClass").strip()

    

    # 4) 저장할 문서
    doc = {
        "user_id": user_id,
        "user_pw": user_pw,
        "name": user_name,
        "class": user_class,
        "created_at": datetime.utcnow(),
    }

    exists = users.find_one(
    {"name": user_name}
    )

    if exists:
        return make_response(
            '<script>alert("이미 사용 중인 닉네임입니다.");location.href="/register";</script>',
            409
        )

    users.insert_one(doc) 
    # 6) 성공 시 로그인 페이지로 이동
    return redirect(url_for("home"))

## 로그아웃
@app.route("/api/logout", methods=["POST"])
def logout():
    session.pop("user_id", None)
    return jsonify({"message": "로그아웃 되었습니다."}), 200

if __name__ == "__main__":
    app.run('0.0.0.0', port=5000, debug=True)