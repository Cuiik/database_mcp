from __future__ import annotations

import argparse
import getpass
import sys
from typing import Any

from .config import connection_profile_exists, save_connection_profile


_ENGINES = ("oracle", "dameng", "mysql", "sqlserver", "postgres")
_DEFAULT_PORTS = {"oracle": 1521, "dameng": 5236, "mysql": 3306, "sqlserver": 1433, "postgres": 5432}
_FIELD_KEYS = ("name", "engine", "host", "port", "username", "role", "catalog", "schema")


class _BackRequested(Exception):
    pass


class _CancelRequested(Exception):
    pass


def _prompt(label: str, default: str | None = None, optional: bool = False) -> str | None:
    if default is not None:
        enter_hint = f"回车使用当前值 [{default}]"
    elif optional:
        enter_hint = "回车留空"
    else:
        enter_hint = "必填"
    while True:
        value = input(f"{label}（{enter_hint}；输入 :back 返回上一步，:cancel 取消）: ").strip()
        if value == ":back":
            raise _BackRequested
        if value == ":cancel":
            raise _CancelRequested
        if value:
            return value
        if default is not None:
            return default
        if optional:
            return None
        print("此项必填，请输入内容。")


def _field_info(field: str, values: dict[str, Any]) -> tuple[str, str | None, bool, str]:
    engine = values.get("engine")
    if field == "name":
        return "连接名称", values.get("name"), False, "name"
    if field == "engine":
        return "数据库类型", values.get("engine"), False, "engine"
    if field == "host":
        return "数据库主机", values.get("host"), False, "host"
    if field == "port":
        default = str(values.get("port", _DEFAULT_PORTS[engine]))
        return "端口", default, False, "port"
    if field == "username":
        return "数据库用户名", values.get("username"), False, "username"
    if field == "role":
        return "权限角色", values.get("role", "read-only"), False, "role"
    if field == "catalog":
        if engine == "oracle":
            return "Oracle 服务名", values.get("service_name"), False, "service_name"
        return "数据库/目录名", values.get("database"), engine != "postgres", "database"
    if field == "schema":
        return "默认 schema", values.get("schema"), True, "schema"
    raise ValueError(f"Unknown connection field: {field}")


def _parse_field(field: str, value: str | None) -> str | int | None:
    if field == "engine":
        options = {str(index): engine for index, engine in enumerate(_ENGINES, start=1)}
        engine = options.get((value or "").lower(), (value or "").lower())
        if engine not in _ENGINES:
            raise ValueError("请选择列表中的数据库类型序号，或输入类型名称。")
        return engine
    if field == "role":
        roles = {"1": "read-only", "2": "read-write", "read-only": "read-only", "read-write": "read-write"}
        role = roles.get((value or "").lower())
        if role is None:
            raise ValueError("请选择 1（只读）或 2（读写）。")
        return role
    if field == "port":
        try:
            port = int(value or "")
        except ValueError as exc:
            raise ValueError("端口必须是 1 到 65535 的整数。") from exc
        if not 1 <= port <= 65535:
            raise ValueError("端口必须是 1 到 65535 的整数。")
        return port
    return value


def _collect_fields(
    values: dict[str, Any],
    start: int = 0,
    end: int | None = None,
    replace_aliases: set[str] | None = None,
) -> bool:
    replace_aliases = replace_aliases if replace_aliases is not None else set()
    index = start
    limit = len(_FIELD_KEYS) if end is None else end
    while index < limit:
        field = _FIELD_KEYS[index]
        label, default, optional, storage_key = _field_info(field, values)
        if field == "engine":
            print("数据库类型选项：")
            for number, engine in enumerate(_ENGINES, start=1):
                print(f"{number}. {engine}")
        elif field == "role":
            print("权限角色选项：\n1. read-only（只读，默认）\n2. read-write（读写）")
        try:
            value = _prompt(label, default, optional)
        except _BackRequested:
            if index == 0:
                print("当前已是第一项，没有更早的内容可返回。")
            else:
                index -= 1
            continue
        except _CancelRequested:
            return False

        try:
            parsed = _parse_field(field, value)
        except ValueError as exc:
            print(str(exc))
            continue

        if field == "name" and connection_profile_exists(str(parsed)):
            print(
                f"连接名称“{parsed}”已存在；覆盖会替换 connections.json 中的连接资料，"
                "并更新操作系统凭据库中该名称对应的密码。"
            )
            print("请选择：\n[1] 覆盖现有连接\n[2] 改用其他连接名称\n[3] 取消配置")
            while True:
                choice = input("请输入 [1/2/3]（回车不会自动覆盖）: ").strip()
                if choice == "1":
                    replace_aliases.add(str(parsed))
                    break
                if choice == "2":
                    values.pop(storage_key, None)
                    break
                if choice == "3" or choice == ":cancel":
                    return False
                print("请输入 [1] 覆盖、[2] 改名或 [3] 取消；回车不会自动覆盖。")
            if choice == "2":
                continue

        old_engine = values.get("engine")
        if field == "engine" and old_engine and old_engine != parsed:
            if values.get("port") == _DEFAULT_PORTS[old_engine]:
                values.pop("port", None)
            values.pop("database", None)
            values.pop("service_name", None)
        values[storage_key] = parsed
        index += 1
    return True


def _print_summary(values: dict[str, Any], replace_existing: bool = False) -> None:
    print("\n连接资料预览（不含密码）：")
    for number, field in enumerate(_FIELD_KEYS, start=1):
        label, _, _, storage_key = _field_info(field, values)
        value = values.get(storage_key)
        if value is None or value == "":
            rendered = "（未设置）"
        elif field == "role":
            rendered = f"{value}（{'只读' if value == 'read-only' else '读写'}）"
        else:
            rendered = str(value)
        print(f"{number}. {label}：{rendered}")
    if replace_existing:
        print("保存结果：将覆盖同名连接资料，并更新操作系统凭据库中的密码。")


def _review(values: dict[str, Any], replace_existing: bool = False) -> str | int:
    while True:
        _print_summary(values, replace_existing)
        print("\n请选择：\n[1] 确认资料并输入密码保存\n[2] 修改某一项\n[3] 取消，不保存")
        choice = input("请输入 [1/2/3]（回车不会自动保存）: ").strip()
        if choice == "1":
            return "save"
        if choice == "3":
            return "cancel"
        if choice == "2":
            while True:
                print("\n请选择要修改的资料项：")
                for number, field in enumerate(_FIELD_KEYS, start=1):
                    label, _, _, _ = _field_info(field, values)
                    print(f"{number}. {label}")
                print("0. 返回资料预览")
                selected = input("请输入序号（:cancel 取消配置）: ").strip()
                if selected == "0" or selected == ":back":
                    break
                if selected == ":cancel":
                    return "cancel"
                if selected.isdigit() and 1 <= int(selected) <= len(_FIELD_KEYS):
                    return int(selected) - 1
                print("请输入列表中的序号，或输入 0 返回资料预览。")
            continue
        if choice == ":cancel":
            return "cancel"
        print("请输入 [1/2/3]；回车不会自动保存。")


def configure_connection() -> int:
    if not sys.stdin.isatty():
        print("连接配置需要交互式终端；请勿在聊天提示中输入数据库密码。", file=sys.stderr)
        return 2

    print("创建本地数据库连接。密码会在隐藏输入后保存到操作系统凭据库。")
    print(
        "重要：连接名称是唯一别名；同名连接在保存时会替换 connections.json 中的资料，"
        "并更新操作系统凭据库中的同名密码；想保留旧连接，请使用新名称。"
    )
    values: dict[str, Any] = {}
    replace_aliases: set[str] = set()
    if not _collect_fields(values, replace_aliases=replace_aliases):
        print("已取消；未保存连接资料。")
        return 1

    while True:
        replace_existing = str(values.get("name", "")) in replace_aliases
        action = _review(values, replace_existing)
        if action == "cancel":
            print("已取消；未保存连接资料或密码。")
            return 1
        if isinstance(action, int):
            edit_end = len(_FIELD_KEYS) if action == 1 else action + 1
            if not _collect_fields(values, action, edit_end, replace_aliases):
                print("已取消；未保存连接资料或密码。")
                return 1
            continue

        password: str | None = None
        return_to_review = False
        while password is None:
            password_action = input("按 Enter 输入隐藏密码；输入 :back 返回资料预览，:cancel 取消: ").strip()
            if password_action == ":back":
                return_to_review = True
                break
            if password_action == ":cancel":
                print("已取消；未保存连接资料或密码。")
                return 1
            if password_action:
                print("请按 Enter 继续，或输入 :back / :cancel。")
                continue
            password = getpass.getpass("数据库密码（输入不会显示）: ") or None
            if password is None:
                print("密码不能为空，连接资料尚未保存；请重新输入。")
        if return_to_review:
            continue
        if password is None:
            continue
        path = save_connection_profile(
            values, password, replace_existing=replace_existing
        )
        print("\n连接资料已保存。")
        print(f"连接名称：{values['name']}；数据库类型：{values['engine']}；权限：{values['role']}")
        print(f"资料文件：{path}；密码已保存到操作系统凭据库（未显示）。")
        print("本次只保存了连接资料，尚未测试数据库连通性。")
        print("下一步：重启/重载 MCP 后，用 list_connections 确认连接名称已加载；再执行只读操作（如 list_schemas）验证数据库连通性。")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="database-mcp")
    parser.add_argument("command", nargs="?", choices=("serve", "configure"), default="serve")
    args = parser.parse_args()
    if args.command == "configure":
        try:
            result = configure_connection()
        except KeyboardInterrupt:
            print("\n已退出。")
            raise SystemExit(130) from None
        raise SystemExit(result)
    from .server import create_server

    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
