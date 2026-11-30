"""A moto Cognito user pool for the CognitoAuthProvider tests (infra-baseline 2.8).

No network: ``mock_aws`` answers every AWS call in-process with fake credentials.
The pool has one group per role, named by ``ROLE_GROUP_MAP``, and an app client
that allows ``ADMIN_USER_PASSWORD_AUTH``, and identity's password rule, as Terraform
will provision it.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import boto3
import pytest
from moto import mock_aws

from app.models.enums import ROLE_GROUP_MAP

REGION = "eu-central-1"


@dataclass(frozen=True)
class Pool:
    client: Any
    pool_id: str
    client_id: str

    def groups_of(self, username: str) -> list[str]:
        reply = self.client.admin_list_groups_for_user(UserPoolId=self.pool_id, Username=username)
        return sorted(group["GroupName"] for group in reply["Groups"])

    def has_user(self, username: str) -> bool:
        try:
            self.client.admin_get_user(UserPoolId=self.pool_id, Username=username)
        except self.client.exceptions.UserNotFoundException:
            return False
        return True

    def attributes_of(self, username: str) -> dict[str, str]:
        reply = self.client.admin_get_user(UserPoolId=self.pool_id, Username=username)
        return {item["Name"]: item["Value"] for item in reply["UserAttributes"]}


@contextmanager
def cognito_pool(monkeypatch: pytest.MonkeyPatch) -> Iterator[Pool]:
    for key, value in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
    }.items():
        monkeypatch.setenv(key, value)
    with mock_aws():
        client = boto3.client("cognito-idp", region_name=REGION)
        pool_id = client.create_user_pool(
            PoolName="hasoub-test",
            # identity's own rule (AUTH_PASSWORD_MIN_LENGTH, no character classes); the
            # pool must not refuse a password identity accepted.
            Policies={
                "PasswordPolicy": {
                    "MinimumLength": 12,
                    "RequireUppercase": False,
                    "RequireLowercase": False,
                    "RequireNumbers": False,
                    "RequireSymbols": False,
                }
            },
        )["UserPool"]["Id"]
        client_id = client.create_user_pool_client(
            UserPoolId=pool_id,
            ClientName="identity",
            ExplicitAuthFlows=["ALLOW_ADMIN_USER_PASSWORD_AUTH"],
        )["UserPoolClient"]["ClientId"]
        for group in ROLE_GROUP_MAP.values():
            client.create_group(UserPoolId=pool_id, GroupName=group)
        yield Pool(client=client, pool_id=pool_id, client_id=client_id)
