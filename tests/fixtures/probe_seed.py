"""订单 3024 的种子数据：虚构集团、会所 A/B、被测员工与 9 条 probe_records。

全部为虚构数据，不含任何真实企业或个人信息。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

import yaml
from sqlalchemy.orm import Session

from probe_app import Org, ProbeRecord, Role, RolePermission, Site, User, UserRole

TEST_USER_CODE = "knowledge-admin-tester"
COLLEAGUE_A_CODE = "knowledge-admin-colleague-a"
COLLEAGUE_B_CODE = "knowledge-admin-colleague-b"
RECORDS_PER_BUCKET = 3
RECORDS_PERMISSION_CODE = "kb.article.write"
MATRIX_PATH = Path(__file__).with_name("role_matrix_knowledge_admin.yml")


@dataclass
class SeedInfo:
    org_id: uuid.UUID
    role_id: uuid.UUID
    tester_id: uuid.UUID
    colleague_a_id: uuid.UUID
    colleague_b_id: uuid.UUID
    site_ids: Dict[str, uuid.UUID] = field(default_factory=dict)
    record_count: int = 0


def load_matrix(path: Optional[Path] = None) -> dict:
    with open(path or MATRIX_PATH, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def seed(session: Session, matrix: dict) -> SeedInfo:
    org_id = uuid.uuid4()
    session.add(
        Org(
            id=org_id,
            org_id=org_id,
            code=matrix["org"]["code"],
            name=matrix["org"]["name"],
        )
    )

    site_ids: Dict[str, uuid.UUID] = {}
    for item in matrix["sites"]:
        site_id = uuid.uuid4()
        session.add(
            Site(
                id=site_id,
                org_id=org_id,
                site_id=site_id,
                code=item["code"],
                name=item["name"],
            )
        )
        site_ids[item["code"]] = site_id

    role_def = matrix["role"]
    role_id = uuid.uuid4()
    session.add(
        Role(
            id=role_id,
            org_id=org_id,
            site_id=None,
            code=role_def["code"],
            name=role_def["name"],
            org_level=bool(role_def["org_level"]),
        )
    )
    for item in matrix["permissions"]["allowed"]:
        session.add(
            RolePermission(
                org_id=org_id,
                site_id=None,
                role_id=role_id,
                permission_code=item["code"],
                scope=item["scope"],
            )
        )

    tester_def = matrix["tester"]
    tester_id = uuid.uuid4()
    colleague_a_id = uuid.uuid4()
    colleague_b_id = uuid.uuid4()
    session.add_all(
        [
            User(
                id=tester_id,
                org_id=org_id,
                site_id=site_ids["A"],
                code=TEST_USER_CODE,
                display_name=tester_def["display_name"],
            ),
            User(
                id=colleague_a_id,
                org_id=org_id,
                site_id=site_ids["A"],
                code=COLLEAGUE_A_CODE,
                display_name=tester_def["colleague_display_name"],
            ),
            User(
                id=colleague_b_id,
                org_id=org_id,
                site_id=site_ids["B"],
                code=COLLEAGUE_B_CODE,
                display_name=tester_def["site_b_colleague_display_name"],
            ),
        ]
    )

    # 先落库用户，避免 probe_records 的 owner_user_id 外键在 PG 上先于 users 插入
    session.flush()

    # org 级授予：user_roles.site_id 为空
    session.add(
        UserRole(org_id=org_id, site_id=None, user_id=tester_id, role_id=role_id)
    )

    buckets = [
        ("A", tester_id, "本人"),
        ("A", colleague_a_id, "同事"),
        ("B", colleague_b_id, "会所B"),
    ]
    record_count = 0
    for site_code, owner_id, label in buckets:
        for index in range(1, RECORDS_PER_BUCKET + 1):
            session.add(
                ProbeRecord(
                    org_id=org_id,
                    site_id=site_ids[site_code],
                    owner_user_id=owner_id,
                    permission_code=RECORDS_PERMISSION_CODE,
                    title="{}-{}-{}（虚构）".format(site_code, label, index),
                )
            )
            record_count += 1

    session.flush()
    return SeedInfo(
        org_id=org_id,
        role_id=role_id,
        tester_id=tester_id,
        colleague_a_id=colleague_a_id,
        colleague_b_id=colleague_b_id,
        site_ids=site_ids,
        record_count=record_count,
    )
