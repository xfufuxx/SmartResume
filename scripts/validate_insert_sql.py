# -*- coding: utf-8 -*-
"""校验 SQL 文件里每条 INSERT 的列数与每行值数是否一致。

用法: python validate_insert_sql.py <file.sql> [file2.sql ...]

只做静态解析，不连数据库：
  - 识别 INSERT INTO ... (col...) VALUES (...),(...);
  - 正确处理单引号字符串（含 '' 转义）、双引号标识符、括号嵌套（JSON 里的 {} 不影响）
"""
import re
import sys


def split_top_level(s):
    """按顶层逗号切分（忽略字符串内、括号内的逗号）。"""
    out, buf, depth, in_s, i = [], [], 0, False, 0
    while i < len(s):
        ch = s[i]
        if in_s:
            buf.append(ch)
            if ch == "'":
                # '' 视为转义的单引号，继续留在字符串里
                if i + 1 < len(s) and s[i + 1] == "'":
                    buf.append(s[i + 1])
                    i += 2
                    continue
                in_s = False
            i += 1
            continue
        if ch == "'":
            in_s = True
            buf.append(ch)
        elif ch == '(':
            depth += 1
            buf.append(ch)
        elif ch == ')':
            depth -= 1
            buf.append(ch)
        elif ch == ',' and depth == 0:
            out.append(''.join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = ''.join(buf).strip()
    if tail:
        out.append(tail)
    return out


def find_inserts(sql):
    """找出所有 INSERT INTO ... VALUES (...)[,(...)]*; 语句。"""
    results = []
    for m in re.finditer(r'INSERT\s+INTO\s+"?public"?\.?"?(\w+)"?\s*\(', sql, re.I):
        tbl = m.group(1)
        start = m.start()
        # 解析列清单：从 m.end()-1 处的 '(' 开始，匹配到配对的 ')'
        i = m.end() - 1
        depth, in_s = 0, False
        while i < len(sql):
            ch = sql[i]
            if in_s:
                if ch == "'":
                    if i + 1 < len(sql) and sql[i + 1] == "'":
                        i += 2
                        continue
                    in_s = False
            elif ch == "'":
                in_s = True
            elif ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
                if depth == 0:
                    break
            i += 1
        cols_raw = sql[m.end():i]
        cols = [c.strip().strip('"') for c in split_top_level(cols_raw)]
        # 跳过后面的 VALUES 关键字
        m2 = re.compile(r'\s*VALUES\s*', re.I).match(sql, i + 1)
        if not m2:
            continue
        # 收集所有 VALUES 元组
        rows = []
        j = m2.end()
        while j < len(sql):
            while j < len(sql) and sql[j] in ' \t\r\n,':
                j += 1
            if j >= len(sql) or sql[j] != '(':
                break
            depth, in_s, k = 0, False, j
            while k < len(sql):
                ch = sql[k]
                if in_s:
                    if ch == "'":
                        if k + 1 < len(sql) and sql[k + 1] == "'":
                            k += 2
                            continue
                        in_s = False
                elif ch == "'":
                    in_s = True
                elif ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            body = sql[j + 1:k]
            rows.append(split_top_level(body))
            j = k + 1
            # 看后面是不是逗号继续
            while j < len(sql) and sql[j] in ' \t\r\n':
                j += 1
            if j < len(sql) and sql[j] == ',':
                j += 1
                continue
            break
        lineno = sql[:start].count('\n') + 1
        results.append((tbl, cols, rows, lineno))
    return results


def check(path):
    sql = open(path, encoding='utf-8').read()
    print(f'===== {path}')
    total_rows = 0
    problems = 0
    for tbl, cols, rows, lineno in find_inserts(sql):
        total_rows += len(rows)
        bad = [(idx, len(r)) for idx, r in enumerate(rows, 1) if len(r) != len(cols)]
        flag = 'OK  ' if not bad else 'FAIL'
        print(f'  [{flag}] line {lineno:>4}  {tbl:<26} 列={len(cols):>2} 行={len(rows):>2}')
        if bad:
            problems += len(bad)
            for idx, n in bad:
                print(f'         └─ 第 {idx} 行有 {n} 个值，应为 {len(cols)} 个（差 {len(cols) - n:+d}）')
                # 打印这行的字段，便于定位
                for c, v in enumerate(rows[idx - 1], 1):
                    short = v if len(v) <= 40 else v[:37] + '...'
                    print(f'              {c:>2}. {short}')
    print(f'  ---- 合计 {total_rows} 行，问题 {problems} 处 ----')
    return problems


if __name__ == '__main__':
    total = 0
    for p in sys.argv[1:]:
        total += check(p)
    print()
    print('校验结果:', '全部通过 ✓' if total == 0 else f'发现 {total} 处列数不匹配 ✗')
    sys.exit(1 if total else 0)
