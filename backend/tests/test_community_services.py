# -*- coding: utf-8 -*-
"""社区服务单元测试 —— 覆盖 ``services/community`` 拆分后的 6 个模块。

策略：使用独立的内存 SQLite（每次用例新建），服务函数只依赖传入的 Session，
因此无需 HTTP、无需清理开发库，可完全并行/重复运行。
"""
import os
import sys
import unittest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
import app.models.auth  # noqa: F401
import app.models.community  # noqa: F401
import app.models.download  # noqa: F401
import app.models.user_content  # noqa: F401

from app.models.auth import User
from app.models.community import (
    COMMENT_STATUS_DELETED,
    POST_STATUS_AUTO_COLLAPSED,
    POST_STATUS_DELETED,
    POST_STATUS_NORMAL,
    POST_VISIBILITY_PRIVATE,
    POST_VISIBILITY_PUBLIC,
    REPORT_STATUS_ADMIN_REVIEW,
    REPORT_STATUS_JURY_VOTING,
    REPORT_STATUS_RESOLVED,
    Post,
)
from app.services.community.comments import CommentService
from app.services.community.config import MAX_COMMENT_LENGTH
from app.services.community.interactions import InteractionService
from app.services.community.posts import PostService
from app.services.community.reports import ReportService
from app.services.community.sanitize import sanitize_html
from app.services.community.users import BlockService, UserService
from app.utils.pagination import decode_cursor


class MemoryDBTestCase(unittest.TestCase):
    """公共夹具：内存库 + 常用角色用户。"""

    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()

        self.author = self._mk_user("alice", role=0, rep=100)
        self.other = self._mk_user("bob", role=0, rep=100)
        self.admin = self._mk_user("root", role=1, rep=100)
        self.juror = self._mk_user("juror", role=2, rep=100)

        # SQL 计数器：断言列表接口的查询次数不随数据量增长（防 N+1 回归）
        self._sql_count = 0

        @event.listens_for(self.engine, "before_cursor_execute")
        def _count_sql(conn, cursor, statement, parameters, context, executemany):
            self._sql_count += 1

    def reset_sql_count(self):
        """清零 SQL 计数。"""
        self._sql_count = 0

    def sql_count(self) -> int:
        """返回自上次清零以来执行的 SQL 条数。"""
        return self._sql_count

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _mk_user(self, name, role=0, rep=100, status=1):
        user = User(
            username=name,
            email="%s@example.com" % name,
            password_hash="x",
            role=role,
            credit_level=3,
            reputation_score=rep,
            status=status,
        )
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user


class SanitizeHtmlTest(unittest.TestCase):
    def test_strips_script_keeps_allowed_tag(self):
        out = sanitize_html("<b>hello</b><script>alert(1)</script>")
        self.assertNotIn("<script", out)
        self.assertIn("<b>", out)

    def test_empty_input_passthrough(self):
        self.assertEqual(sanitize_html(""), "")
        self.assertIsNone(sanitize_html(None))


class PostServiceTest(MemoryDBTestCase):
    def test_create_post_success(self):
        post, info = PostService.create_post(self.db, self.author, "标题", "正文内容")
        self.assertIsNotNone(post)
        self.assertEqual(info["status"], "ok")
        self.assertEqual(post.author_uid, self.author.uid)

    def test_create_post_sanitizes_content(self):
        post, _ = PostService.create_post(
            self.db, self.author, "标题", "<b>加粗</b><script>bad()</script>")
        self.assertNotIn("<script", post.content)

    def test_create_post_rejects_empty_or_too_long(self):
        post, err = PostService.create_post(self.db, self.author, "", "正文")
        self.assertIsNone(post)
        self.assertIn("标题长度", err["error"])

        post, err = PostService.create_post(self.db, self.author, "标题", "")
        self.assertIsNone(post)
        self.assertIn("内容长度", err["error"])

    def test_private_post_visibility(self):
        post, _ = PostService.create_post(
            self.db, self.author, "私密", "内容", visibility=POST_VISIBILITY_PRIVATE)
        self.assertIsNotNone(PostService.get_post(self.db, post.id, self.author))
        self.assertIsNone(PostService.get_post(self.db, post.id, self.other))
        self.assertIsNotNone(PostService.get_post(self.db, post.id, self.admin))

    def test_get_post_includes_images(self):
        post, _ = PostService.create_post(
            self.db, self.author, "带图", "内容",
            image_urls=["https://example.com/a.png"])
        detail = PostService.get_post(self.db, post.id, self.author)
        self.assertEqual(len(detail["images"]), 1)

    def test_list_posts_keyword_and_author_filter(self):
        PostService.create_post(self.db, self.author, "独特关键词", "内容A")
        PostService.create_post(self.db, self.other, "其它标题", "内容B")

        by_kw = PostService.list_posts(self.db, None, keyword="独特关键词")
        self.assertEqual(by_kw["total"], 1)

        by_author = PostService.list_posts(self.db, None, author_uid=self.other.uid)
        self.assertEqual(by_author["total"], 1)

    def test_delete_post_permission(self):
        post, _ = PostService.create_post(self.db, self.author, "待删", "内容")
        self.assertFalse(PostService.delete_post(self.db, post.id, self.other))
        self.assertTrue(PostService.delete_post(self.db, post.id, self.author))
        self.assertEqual(
            self.db.query(Post).filter(Post.id == post.id).first().status,
            POST_STATUS_DELETED,
        )


class CommentServiceTest(MemoryDBTestCase):
    def setUp(self):
        super().setUp()
        self.post, _ = PostService.create_post(self.db, self.author, "帖子", "正文")

    def test_three_level_nesting_and_depth_limit(self):
        c1, _ = CommentService.create_comment(self.db, self.other, self.post.id, "一级")
        self.assertEqual(c1.depth, 0)
        c2, _ = CommentService.create_comment(self.db, self.author, self.post.id, "二级", c1.id)
        self.assertEqual(c2.depth, 1)
        c3, _ = CommentService.create_comment(self.db, self.other, self.post.id, "三级", c2.id)
        self.assertEqual(c3.depth, 2)

        c4, err = CommentService.create_comment(self.db, self.author, self.post.id, "四级", c3.id)
        self.assertIsNone(c4)
        self.assertIn("三级", err["error"])

    def test_comment_length_limit(self):
        comment, err = CommentService.create_comment(
            self.db, self.other, self.post.id, "x" * (MAX_COMMENT_LENGTH + 1))
        self.assertIsNone(comment)
        self.assertIn("评论长度", err["error"])

    def test_comment_tree_hides_deleted(self):
        c1, _ = CommentService.create_comment(self.db, self.other, self.post.id, "一级")
        CommentService.create_comment(self.db, self.author, self.post.id, "二级", c1.id)
        self.assertEqual(CommentService.get_comments(self.db, self.post.id)["total"], 2)

        self.assertTrue(CommentService.delete_comment(self.db, c1.id, self.other))
        tree = CommentService.get_comments(self.db, self.post.id)
        # 父评论删除后：子评论提升为根节点，不随父级一起消失
        self.assertEqual(tree["total"], 1)
        self.assertEqual(len(tree["comments"]), 1)
        self.assertEqual(tree["comments"][0]["depth"], 1)
        self.assertEqual(tree["comments"][0]["replies"], [])

    def test_comment_on_missing_post(self):
        comment, err = CommentService.create_comment(self.db, self.other, 999999, "内容")
        self.assertIsNone(comment)
        self.assertIn("帖子不存在", err["error"])


class InteractionServiceTest(MemoryDBTestCase):
    def setUp(self):
        super().setUp()
        self.post, _ = PostService.create_post(self.db, self.author, "帖子", "正文")
        self.comment, _ = CommentService.create_comment(
            self.db, self.author, self.post.id, "评论")

    def test_like_post_toggle(self):
        first = InteractionService.toggle_like(self.db, self.other, "post", self.post.id)
        self.assertEqual(first, {"liked": True})
        self.assertTrue(InteractionService.check_liked(
            self.db, self.other, "post", self.post.id))
        self.assertEqual(
            self.db.query(Post).filter(Post.id == self.post.id).first().like_count, 1)

        second = InteractionService.toggle_like(self.db, self.other, "post", self.post.id)
        self.assertEqual(second, {"liked": False})
        self.assertEqual(
            self.db.query(Post).filter(Post.id == self.post.id).first().like_count, 0)

    def test_like_comment_toggle(self):
        self.assertEqual(
            InteractionService.toggle_like(self.db, self.other, "comment", self.comment.id),
            {"liked": True})

    def test_like_invalid_target(self):
        result = InteractionService.toggle_like(self.db, self.other, "unknown", 1)
        self.assertIn("error", result)

    def test_bookmark_toggle_and_list(self):
        self.assertEqual(
            InteractionService.toggle_bookmark(self.db, self.other, self.post.id),
            {"bookmarked": True})
        listed = InteractionService.get_user_bookmarks(self.db, self.other)
        self.assertEqual(listed["total"], 1)
        self.assertEqual(listed["posts"][0]["id"], self.post.id)

        self.assertEqual(
            InteractionService.toggle_bookmark(self.db, self.other, self.post.id),
            {"bookmarked": False})
        self.assertEqual(
            InteractionService.get_user_bookmarks(self.db, self.other)["total"], 0)


class ReportServiceTest(MemoryDBTestCase):
    def setUp(self):
        super().setUp()
        self.post, _ = PostService.create_post(self.db, self.author, "被举报", "正文")

    def test_submit_report_mild_goes_to_jury(self):
        report, info = ReportService.submit_report(
            self.db, self.other, "post", self.post.id, "不当内容")
        self.assertEqual(info["status"], "ok")
        self.assertEqual(report.status, REPORT_STATUS_JURY_VOTING)
        self.assertIsNotNone(report.jury_deadline)

    def test_duplicate_report_rejected(self):
        ReportService.submit_report(self.db, self.other, "post", self.post.id, "第一次")
        again, err = ReportService.submit_report(
            self.db, self.other, "post", self.post.id, "第二次")
        self.assertIsNone(again)
        self.assertIn("已举报", err["error"])

    def test_repeated_reports_escalate_severity(self):
        # 无举报时为 MILD(0)；累计满 3 条后自动升级为 HIGH(1)
        self.assertEqual(
            ReportService.determine_severity(self.db, "post", self.post.id, "x"), 0)

        for i in range(3):
            reporter = self._mk_user("reporter%d" % i, rep=100)
            report, info = ReportService.submit_report(
                self.db, reporter, "post", self.post.id, "举报 %d" % i)
            self.assertEqual(info["status"], "ok")

        self.assertEqual(
            ReportService.determine_severity(self.db, "post", self.post.id, "x"), 1)

    def test_jury_vote_permission_and_counter(self):
        report, _ = ReportService.submit_report(
            self.db, self.other, "post", self.post.id, "不当内容")

        denied = ReportService.cast_jury_vote(self.db, self.author, report.id, 1)
        self.assertIn("error", denied)

        voted = ReportService.cast_jury_vote(self.db, self.juror, report.id, 1)
        self.assertEqual(voted["status"], "ok")
        self.assertEqual(voted["yes_count"], 1)

        again = ReportService.cast_jury_vote(self.db, self.juror, report.id, 1)
        self.assertIn("已投过票", again["error"])

    def test_admin_resolve_collapse_content(self):
        """回归：collapse_content 曾因漏导入 POST_STATUS_AUTO_COLLAPSED 抛 NameError。"""
        report, _ = ReportService.submit_report(
            self.db, self.other, "post", self.post.id, "不当内容")
        result = ReportService.resolve_report(
            self.db, self.admin, report.id, 1, "collapse_content", "折叠")
        self.assertEqual(result["status"], "ok")

        refreshed = self.db.query(Post).filter(Post.id == self.post.id).first()
        self.assertEqual(refreshed.status, POST_STATUS_AUTO_COLLAPSED)
        self.assertEqual(
            self.db.query(type(report)).filter(type(report).id == report.id).first().status,
            REPORT_STATUS_RESOLVED,
        )

    def test_admin_resolve_delete_content_and_ban(self):
        report, _ = ReportService.submit_report(
            self.db, self.other, "post", self.post.id, "不当内容")
        ReportService.resolve_report(self.db, self.admin, report.id, 1, "ban_user", "封禁")
        self.assertEqual(
            self.db.query(Post).filter(Post.id == self.post.id).first().status,
            POST_STATUS_DELETED)
        self.assertEqual(
            self.db.query(User).filter(User.uid == self.author.uid).first().status, 0)

    def test_non_admin_cannot_resolve(self):
        report, _ = ReportService.submit_report(
            self.db, self.other, "post", self.post.id, "不当内容")
        result = ReportService.resolve_report(self.db, self.author, report.id, 1, "delete_content")
        self.assertIn("error", result)

    def test_report_missing_target(self):
        report, err = ReportService.submit_report(
            self.db, self.other, "post", 999999, "不存在")
        self.assertIsNone(report)
        self.assertIn("帖子不存在", err["error"])


class UserBlockServiceTest(MemoryDBTestCase):
    def test_user_profile_counts(self):
        post, _ = PostService.create_post(self.db, self.author, "帖子", "正文")
        CommentService.create_comment(self.db, self.author, post.id, "评论")

        profile = UserService.get_user_profile(self.db, self.author)
        self.assertEqual(profile["post_count"], 1)
        self.assertGreaterEqual(profile["comment_count"], 1)
        self.assertEqual(profile["uid"], self.author.uid)

    def test_user_posts_only_own(self):
        PostService.create_post(self.db, self.author, "A", "正文")
        PostService.create_post(self.db, self.other, "B", "正文")
        self.assertEqual(UserService.get_user_posts(self.db, self.author)["total"], 1)

    def test_block_toggle_and_list(self):
        self.assertEqual(
            BlockService.toggle_block(self.db, self.author, self.other.uid),
            {"blocked": True})
        self.assertTrue(BlockService.is_blocked(self.db, self.author.uid, self.other.uid))
        self.assertEqual(len(BlockService.get_blocked_list(self.db, self.author)), 1)

        self.assertEqual(
            BlockService.toggle_block(self.db, self.author, self.other.uid),
            {"blocked": False})
        self.assertFalse(BlockService.is_blocked(self.db, self.author.uid, self.other.uid))

    def test_block_self_rejected(self):
        result = BlockService.toggle_block(self.db, self.author, self.author.uid)
        self.assertIn("error", result)


class QueryEfficiencyTest(MemoryDBTestCase):
    """防回归：列表接口的 SQL 次数必须是常数，不得随数据量增长。"""

    def _make_bookmarks(self, start, count):
        for i in range(start, start + count):
            # 直接造帖：绕开“新用户每日发帖限额”的业务限制，本类只关心查询次数
            post = Post(
                author_uid=self.author.uid,
                title="书签帖 %d" % i,
                content="正文",
                visibility=POST_VISIBILITY_PUBLIC,
                status=POST_STATUS_NORMAL,
            )
            self.db.add(post)
            self.db.commit()
            InteractionService.toggle_bookmark(self.db, self.other, post.id)

    def test_bookmarks_query_count_constant(self):
        self._make_bookmarks(0, 3)
        # 先刷新，避免 commit 后对象过期带来的刷新查询干扰计数
        self.db.refresh(self.other)
        self.reset_sql_count()
        InteractionService.get_user_bookmarks(self.db, self.other, page_size=50)
        few = self.sql_count()

        self._make_bookmarks(3, 6)
        self.db.refresh(self.other)
        self.reset_sql_count()
        result = InteractionService.get_user_bookmarks(self.db, self.other, page_size=50)
        many = self.sql_count()

        self.assertEqual(result["total"], 9)
        self.assertEqual(len(result["posts"]), 9)
        # 书签 3 条与 9 条的 SQL 次数必须一致（计数 + 书签 + 帖子 + 作者）
        self.assertEqual(few, many)
        self.assertLessEqual(many, 4)

    def test_blocked_list_query_count_constant(self):
        for i in range(3):
            BlockService.toggle_block(self.db, self.author, self._mk_user("blk%d" % i).uid)
        self.db.refresh(self.author)
        self.reset_sql_count()
        BlockService.get_blocked_list(self.db, self.author)
        few = self.sql_count()

        for i in range(3, 8):
            BlockService.toggle_block(self.db, self.author, self._mk_user("blk%d" % i).uid)
        self.db.refresh(self.author)
        self.reset_sql_count()
        result = BlockService.get_blocked_list(self.db, self.author)
        many = self.sql_count()

        self.assertEqual(len(result), 8)
        self.assertEqual(few, many)
        self.assertLessEqual(many, 2)


class CursorPaginationTest(MemoryDBTestCase):
    """游标（keyset）分页：完整遍历、无重复、非法游标回退、页深不影响成本。"""

    def _mk_posts(self, n, prefix="p"):
        ids = []
        for i in range(n):
            post = Post(
                author_uid=self.author.uid,
                title="%s%d" % (prefix, i),
                content="正文",
                visibility=POST_VISIBILITY_PUBLIC,
                status=POST_STATUS_NORMAL,
            )
            self.db.add(post)
            self.db.commit()
            ids.append(post.id)
        return ids

    def test_cursor_walk_covers_all_without_duplicates(self):
        created = self._mk_posts(25)
        seen, cursor, pages = [], None, 0
        while True:
            data = PostService.list_posts(self.db, None, page_size=10, cursor=cursor)
            seen.extend(p["id"] for p in data["posts"])
            pages += 1
            self.assertLessEqual(pages, 5, "游标分页未在预期页数内结束")
            cursor = data["next_cursor"]
            if not cursor:
                break
        self.assertEqual(sorted(seen), sorted(created))
        self.assertEqual(len(seen), len(set(seen)))

    def test_new_items_do_not_duplicate_across_pages(self):
        self._mk_posts(10)
        first = PostService.list_posts(self.db, None, page_size=5)
        self.assertTrue(first["next_cursor"])

        self._mk_posts(5, prefix="new")  # 翻页中途插入新帖
        second = PostService.list_posts(
            self.db, None, page_size=5, cursor=first["next_cursor"])

        first_ids = {p["id"] for p in first["posts"]}
        second_ids = {p["id"] for p in second["posts"]}
        self.assertEqual(first_ids & second_ids, set())

    def test_invalid_cursor_falls_back_to_first_page(self):
        self._mk_posts(3)
        normal = PostService.list_posts(self.db, None, page_size=2)
        broken = PostService.list_posts(self.db, None, page_size=2, cursor="not-a-cursor")
        self.assertEqual(
            [p["id"] for p in normal["posts"]], [p["id"] for p in broken["posts"]])

    def test_offset_mode_also_returns_cursor(self):
        self._mk_posts(6)
        data = PostService.list_posts(self.db, None, page=1, page_size=3)
        self.assertTrue(data["has_more"])
        self.assertTrue(data["next_cursor"])
        self.assertEqual(decode_cursor(data["next_cursor"])["id"], data["posts"][-1]["id"])

    def test_last_page_has_no_cursor(self):
        self._mk_posts(4)
        data = PostService.list_posts(self.db, None, page_size=10)
        self.assertFalse(data["has_more"])
        self.assertIsNone(data["next_cursor"])

    def test_hot_order_ignores_cursor(self):
        self._mk_posts(4)
        data = PostService.list_posts(
            self.db, None, page_size=2, order_by="hot", cursor="garbage")
        self.assertEqual(len(data["posts"]), 2)

    def test_query_count_does_not_grow_with_page_depth(self):
        self._mk_posts(30)
        shallow = PostService.list_posts(self.db, None, page_size=5)

        self.reset_sql_count()
        PostService.list_posts(self.db, None, page_size=5, cursor=shallow["next_cursor"])
        shallow_cost = self.sql_count()

        cursor = shallow["next_cursor"]
        for _ in range(4):
            page = PostService.list_posts(self.db, None, page_size=5, cursor=cursor)
            cursor = page["next_cursor"]
            if not cursor:
                break

        self.reset_sql_count()
        PostService.list_posts(self.db, None, page_size=5, cursor=cursor)
        deep_cost = self.sql_count()

        self.assertEqual(shallow_cost, deep_cost)


if __name__ == "__main__":
    unittest.main(verbosity=2)
