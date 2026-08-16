# -*- coding: utf-8 -*-
"""本地测试脚本：注册与登录全流程端到端测试

使用 FastAPI TestClient 模拟 HTTP 请求，mock 掉真实邮件发送，
验证码直接从数据库读取，方便本地无邮件环境也能跑通完整流程。

运行方式（在 backend 目录下）::

    python tests/test_auth_flow.py
"""

import os
import sys
import json
import logging
from datetime import datetime
from unittest.mock import patch

# 确保能 import app 包
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# 导入应用模块
# --------------------------------------------------------------------------- #
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.database import SessionLocal, init_db, engine
from app.models.auth import User, EmailCaptcha, AdminSecretKey
from app.dependencies import reset_rate_limit
import app.utils.security as security_mod
import app.routers.auth as auth_router_mod


# --------------------------------------------------------------------------- #
# Mock 邮件发送：跳过真实 SMTP，直接返回 True
# --------------------------------------------------------------------------- #
_real_send_email = security_mod.send_email_captcha


def _mock_send_email(email: str, captcha_code: str, purpose: str = "register") -> bool:
    """Mock 邮件发送：不真正发邮件，仅打印验证码供测试读取。"""
    logger.info("📧 [MOCK EMAIL] -> %s | purpose=%s | 验证码=%s", email, purpose, captcha_code)
    return True


# 应用 mock
security_mod.send_email_captcha = _mock_send_email
auth_router_mod.send_email_captcha = _mock_send_email


# --------------------------------------------------------------------------- #
# 工具函数
# --------------------------------------------------------------------------- #
def get_captcha_from_db(email: str, purpose: str) -> str:
    """直接从数据库读取最新一条未使用的验证码。"""
    db: Session = SessionLocal()
    try:
        record = (
            db.query(EmailCaptcha)
            .filter(
                EmailCaptcha.email == email,
                EmailCaptcha.purpose == purpose,
                EmailCaptcha.is_used == False,
            )
            .order_by(EmailCaptcha.created_at.desc())
            .first()
        )
        if record is None:
            raise RuntimeError(f"数据库中找不到 {email} 的 {purpose} 验证码")
        return record.captcha_code
    finally:
        db.close()


def cleanup_user(db: Session, email: str):
    """清理指定邮箱的测试数据。"""
    db.query(EmailCaptcha).filter(EmailCaptcha.email == email).delete()
    user = db.query(User).filter(User.email == email).first()
    if user:
        db.query(AdminSecretKey).filter(AdminSecretKey.used_by == user.uid).delete()
        db.delete(user)
    db.commit()


def seed_admin_secret_key(db: Session, key: str):
    """预置一条管理员升级密钥。"""
    record = AdminSecretKey(
        secret_key=key,
        is_used=False,
        created_by=None,
    )
    db.add(record)
    db.commit()
    return record


def print_response(label: str, resp):
    """美化打印响应。"""
    try:
        body = resp.json()
    except Exception:
        body = resp.text
    status_emoji = "✅" if resp.status_code < 400 else "❌"
    print(f"\n{status_emoji} [{label}] HTTP {resp.status_code}")
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return body


# --------------------------------------------------------------------------- #
# 测试用例
# --------------------------------------------------------------------------- #
def test_full_auth_flow():
    """完整流程：注册 → 登录 → 受保护接口 → 重置密码 → 升级管理员。"""
    print("\n" + "=" * 70)
    print("🚀 开始认证模块端到端测试")
    print("=" * 70)

    # 初始化数据库
    init_db()
    print("✅ 数据库已初始化")

    client = TestClient(app)

    # 测试数据
    test_email = f"testuser_{int(datetime.utcnow().timestamp())}@test.com"
    test_username = "测试用户"
    test_password = "Test1234"
    new_password = "NewPass5678"
    admin_secret_key = "test-admin-secret-key-for-upgrade-1234567890"

    # 清理可能存在的旧数据
    db = SessionLocal()
    try:
        cleanup_user(db, test_email)
        db.query(AdminSecretKey).filter(AdminSecretKey.secret_key == admin_secret_key).delete()
        db.commit()
        # 预置管理员密钥
        seed_admin_secret_key(db, admin_secret_key)
    finally:
        db.close()

    # 重置限流计数器
    reset_rate_limit("all")

    # ---------------------------------------------------------------- #
    # 1. 发送注册验证码
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 1: 发送注册验证码 ---")
    resp = client.post("/api/auth/captcha/register", json={"email": test_email})
    body = print_response("发送注册验证码", resp)
    assert resp.status_code == 200, "发送注册验证码失败"
    assert body["code"] == 200
    print("✅ 注册验证码已发送（mock）")

    # 从数据库读取验证码
    captcha_code = get_captcha_from_db(test_email, "register")
    print(f"📝 从数据库读取到验证码: {captcha_code}")

    # ---------------------------------------------------------------- #
    # 2. 用户注册
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 2: 用户注册 ---")
    register_payload = {
        "email": test_email,
        "username": test_username,
        "password": test_password,
        "captcha_code": captcha_code,
    }
    resp = client.post("/api/auth/register", json=register_payload)
    body = print_response("用户注册", resp)
    assert resp.status_code == 200, "注册失败"
    assert body["code"] == 200
    assert "uid" in body["data"]
    print("✅ 用户注册成功，未自动登录")

    # 验证：重复注册同一邮箱应失败
    reset_rate_limit("all")
    resp = client.post("/api/auth/captcha/register", json={"email": test_email})
    body = print_response("重复邮箱注册应被拒", resp)
    assert resp.status_code == 409, "重复邮箱应被拒绝"
    print("✅ 重复邮箱注册被正确拦截")

    # ---------------------------------------------------------------- #
    # 3. 登录
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 3: 邮箱密码登录 ---")
    reset_rate_limit("all")
    login_payload = {"email": test_email, "password": test_password}
    resp = client.post("/api/auth/login", json=login_payload)
    body = print_response("登录", resp)
    assert resp.status_code == 200, "登录失败"
    assert body["code"] == 200
    access_token = body["data"]["token"]["access_token"]
    user_info = body["data"]["user"]
    assert user_info["email"] == test_email
    assert user_info["role"] == "user"
    print(f"✅ 登录成功，获得 access_token: {access_token[:30]}...")

    # 验证：错误密码登录应失败
    reset_rate_limit("all")
    wrong_payload = {"email": test_email, "password": "WrongPassword999"}
    resp = client.post("/api/auth/login", json=wrong_payload)
    body = print_response("错误密码登录应失败", resp)
    assert resp.status_code == 401, "错误密码应被拒绝"
    print("✅ 错误密码登录被正确拦截")

    # ---------------------------------------------------------------- #
    # 4. 未登录访问受保护接口应被拒
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 4: 未登录访问受保护接口 ---")
    resp = client.post("/api/auth/logout")
    body = print_response("未登录访问登出接口", resp)
    assert resp.status_code == 401, "未登录应被拒绝"
    print("✅ 未登录访问被正确拦截")

    # ---------------------------------------------------------------- #
    # 5. 已登录访问受保护接口（登出）
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 5: 已登录访问登出接口 ---")
    headers = {"Authorization": f"Bearer {access_token}"}
    resp = client.post("/api/auth/logout", headers=headers)
    body = print_response("登出", resp)
    assert resp.status_code == 200, "登出失败"
    assert body["code"] == 200
    print("✅ 登出成功")

    # 验证：登出后旧 token 应失效
    print("\n--- 步骤 5.1: 验证登出后旧 token 失效 ---")
    resp = client.post("/api/auth/logout", headers=headers)
    body = print_response("登出后再用旧 token", resp)
    assert resp.status_code == 401, "旧 token 应已失效"
    print("✅ 登出后旧 token 已正确失效")

    # ---------------------------------------------------------------- #
    # 6. 重新登录，准备后续测试
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 6: 重新登录 ---")
    reset_rate_limit("all")
    resp = client.post("/api/auth/login", json=login_payload)
    body = print_response("重新登录", resp)
    assert resp.status_code == 200, "重新登录失败"
    access_token = body["data"]["token"]["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    print(f"✅ 重新登录成功，新 token: {access_token[:30]}...")

    # ---------------------------------------------------------------- #
    # 7. Token 刷新
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 7: Token 刷新 ---")
    refresh_payload = {"refresh_token": access_token}
    resp = client.post("/api/auth/refresh-token", json=refresh_payload)
    body = print_response("Token 刷新", resp)
    assert resp.status_code == 200, "Token 刷新失败"
    assert body["code"] == 200
    new_access_token = body["data"]["access_token"]
    print(f"✅ Token 刷新成功，新 token: {new_access_token[:30]}...")

    # ---------------------------------------------------------------- #
    # 8. 发送重置密码验证码
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 8: 发送重置密码验证码 ---")
    reset_rate_limit("all")
    resp = client.post("/api/auth/captcha/reset-password", json={"email": test_email})
    body = print_response("发送重置密码验证码", resp)
    assert resp.status_code == 200, "发送重置密码验证码失败"
    print("✅ 重置密码验证码已发送（mock）")

    reset_captcha = get_captcha_from_db(test_email, "reset_password")
    print(f"📝 从数据库读取到重置密码验证码: {reset_captcha}")

    # ---------------------------------------------------------------- #
    # 9. 重置密码
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 9: 重置密码 ---")
    reset_rate_limit("all")
    reset_payload = {
        "email": test_email,
        "captcha_code": reset_captcha,
        "new_password": new_password,
    }
    resp = client.post("/api/auth/reset-password", json=reset_payload)
    body = print_response("重置密码", resp)
    assert resp.status_code == 200, "重置密码失败"
    assert body["code"] == 200
    print("✅ 密码重置成功")

    # 验证：重置密码后旧 token 应失效
    print("\n--- 步骤 9.1: 验证重置密码后旧 token 失效 ---")
    resp = client.post("/api/auth/logout", headers=headers)
    body = print_response("重置密码后用旧 token", resp)
    assert resp.status_code == 401, "重置密码后旧 token 应已失效"
    print("✅ 重置密码后旧 token 已正确失效")

    # 验证：旧密码登录应失败
    print("\n--- 步骤 9.2: 验证旧密码登录失败 ---")
    reset_rate_limit("all")
    resp = client.post("/api/auth/login", json=login_payload)
    body = print_response("旧密码登录", resp)
    assert resp.status_code == 401, "旧密码应无法登录"
    print("✅ 旧密码登录被正确拒绝")

    # 验证：新密码登录应成功
    print("\n--- 步骤 9.3: 验证新密码登录成功 ---")
    reset_rate_limit("all")
    new_login_payload = {"email": test_email, "password": new_password}
    resp = client.post("/api/auth/login", json=new_login_payload)
    body = print_response("新密码登录", resp)
    assert resp.status_code == 200, "新密码应能登录"
    access_token = body["data"]["token"]["access_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    print(f"✅ 新密码登录成功，token: {access_token[:30]}...")

    # ---------------------------------------------------------------- #
    # 10. 升级为管理员
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 10: 升级为管理员 ---")
    upgrade_payload = {"admin_secret_key": admin_secret_key}
    resp = client.post("/api/auth/admin/upgrade", json=upgrade_payload, headers=headers)
    body = print_response("升级管理员", resp)
    assert resp.status_code == 200, "升级管理员失败"
    assert body["data"]["role"] == "admin"
    print("✅ 管理员升级成功")

    # ---------------------------------------------------------------- #
    # 11. 普通用户访问管理员接口应被拒（需用新普通用户验证）
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 11: 管理员修改用户诚信等级 ---")
    # 当前用户已是管理员，可以访问管理员接口
    # 先获取自己的 uid
    db = SessionLocal()
    try:
        current_user = db.query(User).filter(User.email == test_email).first()
        target_uid = current_user.uid
    finally:
        db.close()

    update_credit_payload = {"uid": target_uid, "credit_level": 80.0}
    resp = client.put(
        "/api/auth/admin/user/credit-level",
        json=update_credit_payload,
        headers=headers,
    )
    body = print_response("管理员修改诚信等级", resp)
    assert resp.status_code == 200, "修改诚信等级失败"
    assert body["data"]["new_credit_level"] == 80.0
    print("✅ 管理员修改诚信等级成功")

    # ---------------------------------------------------------------- #
    # 12. 验证管理员密钥已被标记使用
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 12: 验证管理员密钥一次性使用 ---")
    reset_rate_limit("all")
    # 用另一个新用户验证密钥已失效
    second_email = f"testuser2_{int(datetime.utcnow().timestamp())}@test.com"
    db = SessionLocal()
    try:
        cleanup_user(db, second_email)
        # 为第二个用户直接创建账号（绕过验证码流程）
        from app.utils.security import hash_password
        second_user = User(
            email=second_email,
            username="测试用户2",
            password_hash=hash_password("Test1234"),
            role="user",
            credit_level=100.0,
            token_version=0,
            is_active=True,
        )
        db.add(second_user)
        db.commit()
        db.refresh(second_user)
        second_uid = second_user.uid
    finally:
        db.close()

    reset_rate_limit("all")
    resp = client.post("/api/auth/login", json={"email": second_email, "password": "Test1234"})
    body = print_response("第二个用户登录", resp)
    assert resp.status_code == 200
    second_token = body["data"]["token"]["access_token"]
    second_headers = {"Authorization": f"Bearer {second_token}"}

    # 第二个用户尝试用已使用的密钥升级
    resp = client.post(
        "/api/auth/admin/upgrade",
        json={"admin_secret_key": admin_secret_key},
        headers=second_headers,
    )
    body = print_response("第二个用户用已使用密钥升级", resp)
    assert resp.status_code == 400, "已使用的密钥应被拒绝"
    print("✅ 已使用的管理员密钥被正确拒绝")

    # ---------------------------------------------------------------- #
    # 13. 普通用户访问管理员接口应被拒
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 13: 普通用户访问管理员接口应被拒 ---")
    resp = client.put(
        "/api/auth/admin/user/credit-level",
        json={"uid": second_uid, "credit_level": 50.0},
        headers=second_headers,
    )
    body = print_response("普通用户访问管理员接口", resp)
    assert resp.status_code == 403, "普通用户应被拒绝"
    print("✅ 普通用户访问管理员接口被正确拦截")

    # ---------------------------------------------------------------- #
    # 14. 参数校验测试
    # ---------------------------------------------------------------- #
    print("\n--- 步骤 14: 参数校验测试 ---")
    reset_rate_limit("all")
    # 邮箱格式错误
    resp = client.post("/api/auth/login", json={"email": "invalid-email", "password": "Test1234"})
    body = print_response("邮箱格式错误", resp)
    assert resp.status_code == 422, "邮箱格式错误应被拦截"
    print("✅ 邮箱格式校验生效")

    # 密码强度不足
    reset_rate_limit("all")
    resp = client.post(
        "/api/auth/captcha/register",
        json={"email": "weak@test.com"},
    )
    if resp.status_code == 200:
        weak_captcha = get_captcha_from_db("weak@test.com", "register")
        resp = client.post(
            "/api/auth/register",
            json={
                "email": "weak@test.com",
                "username": "弱密码用户",
                "password": "123",  # 太短
                "captcha_code": weak_captcha,
            },
        )
        body = print_response("弱密码注册", resp)
        assert resp.status_code == 422, "弱密码应被拦截"
        print("✅ 密码强度校验生效")

    # ---------------------------------------------------------------- #
    # 清理测试数据
    # ---------------------------------------------------------------- #
    print("\n--- 清理测试数据 ---")
    db = SessionLocal()
    try:
        cleanup_user(db, test_email)
        cleanup_user(db, second_email)
        cleanup_user(db, "weak@test.com")
        db.query(AdminSecretKey).filter(AdminSecretKey.secret_key == admin_secret_key).delete()
        db.commit()
    finally:
        db.close()
    print("✅ 测试数据已清理")

    # ---------------------------------------------------------------- #
    # 测试总结
    # ---------------------------------------------------------------- #
    print("\n" + "=" * 70)
    print("🎉 所有测试用例通过！")
    print("=" * 70)
    print("""
测试覆盖项：
  ✅ 1.  发送注册验证码
  ✅ 2.  用户注册（含验证码校验）
  ✅ 3.  邮箱密码登录
  ✅ 4.  未登录访问受保护接口拦截
  ✅ 5.  已登录登出
  ✅ 6.  登出后旧 token 失效
  ✅ 7.  Token 刷新
  ✅ 8.  发送重置密码验证码
  ✅ 9.  重置密码 + 旧 token 全局失效
  ✅ 10. 管理员密钥升级
  ✅ 11. 管理员修改用户诚信等级
  ✅ 12. 管理员密钥一次性使用
  ✅ 13. 普通用户访问管理员接口拦截
  ✅ 14. 参数校验（邮箱格式、密码强度）
""")


if __name__ == "__main__":
    try:
        test_full_auth_flow()
    except AssertionError as e:
        print(f"\n❌ 测试断言失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    except Exception as e:
        print(f"\n💥 测试发生异常: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
