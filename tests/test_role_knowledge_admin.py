"""【S2-IAM-028】knowledge_admin（知识管理员，org 级）权限回归测试。

覆盖：6 个允许项 x 会所 A/B、12 个禁止项 x 会所 A/B（共 36 条参数化用例）、
kb.article.write 的 records 探针跨会所 9 条、crm.member.read_basic 403、
org 级角色拒绝带 site_id 授予。
"""
from __future__ import annotations

import pytest

import probe_app

ROLE_CODE = "knowledge_admin"
SITE_IDS = ["A", "B"]

# (权限点, 期望范围)
ALLOWED = [
    ("kb.article.read", "org"),
    ("kb.article.write", "org"),
    ("kb.article.publish", "org"),
    ("kb.sop.manage", "org"),
    ("ai.review.approve", "org"),
    ("ai.assistant.use", "self"),
]

FORBIDDEN = [
    "crm.member.read_basic",
    "crm.member.read",
    "crm.export",
    "opp.demand.read",
    "lead.prospect.read",
    "front.visitor.read",
    "space.booking.read",
    "event.manage",
    "dash.site.read",
    "dash.exec.read",
    "iam.user.read",
    "sys.config.manage",
]

EXPECTED_RECORDS = 9


def _case_id(code: str, site: str) -> str:
    return "{}-{}-{}".format(ROLE_CODE, code, site)


def _params(codes, expected_status: int):
    return [
        pytest.param(code, site, expected_status, id=_case_id(code, site))
        for code in codes
        for site in SITE_IDS
    ]


def _describe(code: str, site: str, expected: int, actual: int, body: str) -> str:
    return (
        "role={} permission={} site={} expected={} actual={} body={}".format(
            ROLE_CODE,
            code,
            site,
            expected,
            actual,
            body,
        )
    )


@pytest.mark.parametrize(
    "code,site,expected", _params([c for c, _ in ALLOWED], 200)
)
def test_allowed_permissions(client, headers, code, site, expected):
    resp = client.get("/__probe__/{}".format(code), headers=headers(site))
    assert resp.status_code == expected, _describe(
        code, site, expected, resp.status_code, resp.text
    )
    # 会所维度必须真的被解析：响应体 site 必须等于本次请求所用的会所
    assert resp.json()["site"] == site, (
        "role={} permission={} site={} expected_site={} actual_site={} body={}".format(
            ROLE_CODE, code, site, site, resp.json().get("site"), resp.text
        )
    )


@pytest.mark.parametrize("code,site,expected", _params(FORBIDDEN, 403))
def test_forbidden_permissions(client, headers, code, site, expected):
    resp = client.get("/__probe__/{}".format(code), headers=headers(site))
    assert resp.status_code == expected, _describe(
        code, site, expected, resp.status_code, resp.text
    )
    # 403 响应体同样回显解析到的会所，防止「一律按主会所解析」也能全绿
    assert resp.json()["site"] == site, (
        "role={} permission={} site={} expected_site={} actual_site={} body={}".format(
            ROLE_CODE, code, site, site, resp.json().get("site"), resp.text
        )
    )


def test_kb_article_write_records_span_both_sites(client, headers, seed):
    expected_site_ids = {str(seed.site_ids["A"]), str(seed.site_ids["B"])}
    for site in SITE_IDS:
        resp = client.get("/__probe__/kb.article.write/records", headers=headers(site))
        assert resp.status_code == 200, _describe(
            "kb.article.write/records", site, 200, resp.status_code, resp.text
        )
        records = resp.json()["records"]
        assert len(records) == EXPECTED_RECORDS, (
            "role={} permission=kb.article.write/records site={} expected_records={} "
            "actual_records={} body={}".format(
                ROLE_CODE, site, EXPECTED_RECORDS, len(records), resp.text
            )
        )
        # 9 条必须跨两个会所：site_id 集合恰好等于 {会所 A, 会所 B}
        actual_site_ids = {r["site_id"] for r in records}
        assert actual_site_ids == expected_site_ids, (
            "role={} permission=kb.article.write/records site={} expected_site_ids={} "
            "actual_site_ids={} body={}".format(
                ROLE_CODE, site, sorted(expected_site_ids), sorted(actual_site_ids), resp.text
            )
        )


def test_crm_member_read_basic_denied(client, headers):
    results = []
    for site in SITE_IDS:
        resp = client.get("/__probe__/crm.member.read_basic", headers=headers(site))
        assert resp.status_code == 403, _describe(
            "crm.member.read_basic", site, 403, resp.status_code, resp.text
        )
        body = resp.json()
        assert body["error"] == "permission_denied", (
            "role={} permission=crm.member.read_basic site={} expected_error=permission_denied "
            "actual_error={} body={}".format(ROLE_CODE, site, body.get("error"), resp.text)
        )
        results.append((resp.status_code, body["error"]))
    assert results[0] == results[1], "两种会所身份结果不一致: {}".format(results)


def test_org_role_rejects_site_id(client, seed):
    payload = {"user_id": str(seed.colleague_a_id), "role_code": ROLE_CODE}

    with_site = dict(payload, site_id=str(seed.site_ids["A"]))
    resp = client.post("/iam/user-roles", json=with_site)
    assert resp.status_code == 400, _describe(
        "grant knowledge_admin with site_id", "A", 400, resp.status_code, resp.text
    )
    assert resp.json()["error"] == "org_role_site_not_allowed", resp.text

    without_site = dict(payload, site_id=None)
    resp = client.post("/iam/user-roles", json=without_site)
    assert resp.status_code == 201, _describe(
        "grant knowledge_admin without site_id", "-", 201, resp.status_code, resp.text
    )


def _grant(db_session, seed, user_id, site_id):
    """直接写入 user_roles，构造 org 级（site_id 为空）或会所级授予。"""
    db_session.add(
        probe_app.UserRole(
            org_id=seed.org_id,
            site_id=site_id,
            user_id=user_id,
            role_id=seed.role_id,
        )
    )
    db_session.flush()


def _probe(client, user_id, site, code="kb.article.read"):
    return client.get(
        "/__probe__/{}".format(code),
        headers={"X-Site-Id": site, "X-User-Id": str(user_id)},
    )


def test_site_scoped_grant_applies_only_to_its_site(db_session, seed, client):
    """带 site_id 的授予只在该会所生效，换到另一会所必须 403。"""
    _grant(db_session, seed, seed.colleague_a_id, seed.site_ids["A"])

    granted = _probe(client, seed.colleague_a_id, "A")
    assert granted.status_code == 200, _describe(
        "kb.article.read", "A", 200, granted.status_code, granted.text
    )
    assert granted.json()["site"] == "A", granted.text

    other = _probe(client, seed.colleague_a_id, "B")
    assert other.status_code == 403, _describe(
        "kb.article.read", "B", 403, other.status_code, other.text
    )
    assert other.json()["error"] == "permission_denied", other.text
    assert other.json()["site"] == "B", other.text


def test_org_level_grant_applies_to_both_sites(db_session, seed, client):
    """org 级授予（site_id 为空）在会所 A、B 两种身份下都生效。"""
    _grant(db_session, seed, seed.colleague_b_id, None)

    for site in SITE_IDS:
        resp = _probe(client, seed.colleague_b_id, site)
        assert resp.status_code == 200, _describe(
            "kb.article.read", site, 200, resp.status_code, resp.text
        )
        assert resp.json()["site"] == site, resp.text


def test_require_permission_dependency_fixed_code(client, headers):
    """固定权限点路由走 require_permission(code)：允许项 200，禁止项 403。"""
    for site in SITE_IDS:
        allowed = client.get(
            "/__probe__/fixed/kb.article.read", headers=headers(site)
        )
        assert allowed.status_code == 200, _describe(
            "fixed/kb.article.read", site, 200, allowed.status_code, allowed.text
        )
        assert allowed.json()["site"] == site, allowed.text

        denied = client.get(
            "/__probe__/fixed/crm.member.read_basic", headers=headers(site)
        )
        assert denied.status_code == 403, _describe(
            "fixed/crm.member.read_basic", site, 403, denied.status_code, denied.text
        )
        assert denied.json()["error"] == "permission_denied", denied.text
        assert denied.json()["site"] == site, denied.text


def test_matrix_matches_contract(matrix):
    yml_allowed = sorted(item["code"] for item in matrix["permissions"]["allowed"])
    yml_forbidden = sorted(matrix["permissions"]["forbidden"])
    assert yml_allowed == sorted(code for code, _ in ALLOWED)
    assert yml_forbidden == sorted(FORBIDDEN)
    assert matrix["role"]["code"] == ROLE_CODE
    assert matrix["role"]["org_level"] is True
