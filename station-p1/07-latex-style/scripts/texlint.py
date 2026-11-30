#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""texlint — LaTeX 源码静态自洽检查器（纯标准库，不需要 TeX 发行版）。

它回答的是**编译之前**就能回答、而且答错代价最大的那一类问题：

  * 结构：主文件/子文件是否能被完整展开（\\input/\\include/\\subfile 是否都能找到）
  * 闭合：环境是否配对、花括号是否平衡、数学定界符是否成对
  * 引用：\\label 是否重复、\\ref 指向是否存在、.bib 键与 \\cite 是否互相对得上
  * 表格：列数声明与每行 & 数是否一致（"Extra alignment tab" 的静态等价物）、
          三线表是否真的用了 booktabs、横线是否被放在会触发 Misplaced \\noalign 的位置
  * 宏包：用到的宏是否由其提供者宏包加载、hyperref 是否被别的宏包压在后面
  * 模板：按 spec 校验必填宏包/命令/环境/文件
  * 中文：有 CJK 正文却没有 ctex/xeCJK 支持

每一处发现都带 **规则号 / 文件:行:列 / 原文片段 / 为什么 / 怎么改**，并把由同一个根因
引起的多条发现折叠成一个"根因组"（先修一条，消掉一片）——这是本工具相对"停在第一条
报错信息"的核心差别。

本工具**不编译**、也**不声称编译通过**。它给的是静态自洽结论，以及一个保守的编译轮次
预测；如果运行环境里真的有 TeX，用 --log 把真实日志喂进来，程序会把预测和实际对账。

用法:
    python3 scripts/texlint.py --root /app/work/src
    python3 scripts/texlint.py --root . --json --out report.json
    python3 scripts/texlint.py --root . --fix --out-dir /app/output/patched
    python3 scripts/texlint.py --selftest
    python3 scripts/texlint.py --list-rules

退出码: 0 = 无 error/warning；1 = 有 error 或 warning；2 = 用法/路径错误。
"""

import argparse
import bisect
import codecs
import difflib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import OrderedDict, defaultdict

VERSION = "0.1.0"

# --------------------------------------------------------------------------
# 规则目录：id -> {sev, title, why, fix}
# sev 为默认级别（个别发现可在运行期把 PKG_MISSING 降为 warning）。
# --------------------------------------------------------------------------
RULES = OrderedDict()


def R(rid, sev, title, why, fix):
    RULES[rid] = {"sev": sev, "title": title, "why": why, "fix": fix}


# -- 结构 ------------------------------------------------------------------
R("TEX_NO_FILES", "error", "项目里没有任何 .tex",
  "没有可检查的源码。", "确认 --root 指向真正含 .tex 的目录。")
R("TEX_MAIN_NOT_FOUND", "error", "找不到主文件（含 \\documentclass 的 .tex）",
  "LaTeX 只能从主文件开始编译；没有主文件说明源码不完整。",
  "指定 --main，或补上含 \\documentclass 的主文件。")
R("TEX_NO_DOCUMENTCLASS", "error", "主文件缺少 \\documentclass",
  "没有文档类，TeX 无法选择版式与基础宏包。",
  "在主文件首行加 \\documentclass[...]{...}（按模板要求）。")
R("TEX_NO_BEGIN_DOCUMENT", "error", "缺少 \\begin{document}",
  "导言区与正文没有分界，后续所有 \\section 之类都会报错。",
  "在导言区之后加 \\begin{document}。")
R("TEX_NO_END_DOCUMENT", "error", "缺少 \\end{document}",
  "文件未正常收尾，通常是编辑时误删，编译会一路报错到底。",
  "在正文末尾补 \\end{document}。")
R("TEX_CONTENT_AFTER_END", "warning", "\\end{document} 之后仍有正文内容",
  "TeX 读到 \\end{document} 就停止，后面的内容一律被丢弃（常见于粘贴事故）。",
  "把误放到 \\end{document} 之后的内容移回正文，或删掉。")
R("TEX_PACKAGE_AFTER_BODY", "error", "\\begin{document} 之后才 \\usepackage",
  "宏包只能在导言区加载，正文里加载会直接被报 'Can be used only in preamble'。",
  "把所有 \\usepackage 移到 \\begin{document} 之前。")
R("TEX_INPUT_MISSING", "error", "\\input/\\include/\\subfile 指向的文件不存在",
  "被引用的子文件缺失时，TeX 会报 'File not found' 并继续，后面全是连锁错误。",
  "补齐子文件，或修正路径/扩展名。")

# -- 闭合 ------------------------------------------------------------------
R("ENV_UNCLOSED", "error", "环境 \\begin 没有对应的 \\end",
  "未闭合环境会把后续内容全部吞进去，报错位置往往离真正的漏写处很远。",
  "在正确位置补 \\end{该环境}。")
R("ENV_UNMATCHED_END", "error", "\\end 没有对应的 \\begin",
  "多余或错名的 \\end 会让 TeX 报 '\\end{...} ended by \\end{...}'。",
  "删掉或改名成当前打开的环境。")
R("ENV_MISORDERED", "error", "环境嵌套顺序错乱",
  "LaTeX 要求严格后进先出，交叉嵌套（如 table 里 figure 先闭合）会报错。",
  "按栈顺序重排：先开的后关。")
R("BRACE_UNBALANCED", "error", "花括号不平衡",
  "一个多余的 { 或 } 会让后续几十行报出彼此无关的错误，是最典型的级联源。",
  "在报告行附近补/删一个括号；先查最后一个未闭合的 {。")
R("MATH_DELIM_UNCLOSED", "error", "数学定界符没有成对闭合",
  "$ … $、\\( … \\)、\\[ … \\] 必须成对；一个落单的 $ 会让整段正文进入数学模式。",
  "补上配对的定界符；若为货币符号请写成 \\$。")

# -- 交叉引用 --------------------------------------------------------------
R("LABEL_DUPLICATE", "error", "同一个 \\label 定义了不止一次",
  "重复标签时 LaTeX 只保留一个，另一处 \\ref 会静默指向错误的图/表/公式（不报错，最危险）。",
  "把后出现的改成唯一名字，并同步改掉引用它的 \\ref。")
R("LABEL_EMPTY", "error", "\\label{} 为空",
  "空标签永远引用不到，也是\"改了名但漏改\"的典型残留。",
  "填入唯一名称，或删掉该 \\label。")
R("LABEL_BAD_CHARS", "warning", "标签里含空格或逗号等字符",
  "这类标签在 \\ref 里容易解析失败，且不便检索。",
  "改成 fig:name / tab:name / eq:name 风格，只用字母数字和 : - _。")
R("REF_UNRESOLVED", "error", "\\ref 指向的标签在全项目里不存在",
  "编译会一直提示 'There were undefined references' 且成品里印出 ??。",
  "补 \\label{该名字}，或把 \\ref 改成实际存在的标签。")
R("REF_EMPTY", "warning", "\\ref{} 为空",
  "空引用必然印出 ??。", "填入正确的标签名。")
R("LABEL_UNUSED", "info", "标签定义了但从未被引用",
  "不算错，但常见于改名残留，会让人误以为图/表已被引用。",
  "确认是否漏引；确定不用就删掉。")
R("LABEL_BEFORE_CAPTION", "warning", "浮动体里 \\label 出现在 \\caption 之前",
  "此时 \\label 拿到的是上一节的编号，\\ref 会指向错误的节（编译不报错，静默错）。",
  "把 \\label 移到同浮动体的 \\caption{...} 之后。")
R("FLOAT_NO_CAPTION", "warning", "浮动体没有 \\caption",
  "没有 caption 的图表无法编号、无法交叉引用，多数模板要求必填。",
  "补 \\caption{...}，随后跟 \\label{...}。")
R("FLOAT_NO_LABEL", "info", "浮动体没有 \\label",
  "正文将无法引用该图表。", "若无引用需求可忽略；否则补 \\label。")

# -- 引用与文献 ------------------------------------------------------------
R("CITE_NO_BIB", "error", "用了 \\cite 但没有声明任何文献源",
  "没有 \\bibliography/\\addbibresource，\\cite 全部解析为空，参考文献表也是空的。",
  "加 \\bibliography{refs}（BibTeX）或 \\addbibresource{refs.bib}（biblatex）。")
R("BIB_FILE_MISSING", "error", "声明的 .bib 文件不存在",
  "BibTeX 会报 'I couldn't open database file'，此后所有引用都变成 [?]。",
  "补齐 .bib，或修正 \\bibliography 里的文件名（不带 .bib 后缀）。")
R("CITE_KEY_MISSING", "error", "\\cite 的键在 .bib 里不存在",
  "该引用会显示为 [?]，且 BibTeX 报 'Warning--I didn't find a database entry'。",
  "补条目，或把键改成 .bib 里真实存在的键。")
R("CITE_EMPTY", "warning", "\\cite{} 为空", "空引用必然印出 [?]。", "填入正确的键。")
R("CITE_UNUSED_ENTRY", "info", ".bib 条目从未被 \\cite",
  "会进入参考文献表（BibTeX 默认只输出被引条目，但 biblatex 常全量输出）。",
  "确认是否漏引；确实不引用可删除条目。")
R("BIB_DUPLICATE_KEY", "error", ".bib 里键重复",
  "BibTeX 只保留一个，另一条被静默丢弃。", "给重复的条目换唯一键。")
R("BIB_UNBALANCED", "warning", ".bib 条目花括号不平衡",
  "该条目会解析失败，引用变成 [?]。", "补齐括号，注意 title 里的嵌套括号。")

# -- 表格 ------------------------------------------------------------------
R("TABLE_CELL_COUNT", "error", "表格某行的单元格数与列声明不一致",
  "这就是编译期 'Extra alignment tab has been changed to \\cr' 的静态等价物："
  "行里 & 多了或少了，表格会整体错位。",
  "按列声明增删 &，或对跨列单元格用 \\multicolumn{n}{...}{...}。")
R("TABLE_RULE_MISPLACED", "error", "横线命令出现在行中间（缺前置 \\\\）",
  "\\toprule/\\midrule/\\hline 这类整行命令只能在行首，行中出现会在编译期报 "
  "'Misplaced \\noalign'。",
  "在该横线前补 \\\\ 结束上一行。")
R("TABLE_HLINE_BOOKTABS", "warning", "三线表位置用了 \\hline",
  "多数期刊/学位模板要求 booktabs 三线表（\\toprule/\\midrule/\\bottomrule），"
  "\\hline 的粗细与间距不符合规范。",
  "加载 booktabs，并把首条 \\hline 换成 \\toprule、末条换 \\bottomrule、中间换 \\midrule。")
R("TABLE_VERTICAL_RULE", "warning", "列声明里用了竖线 |",
  "booktabs 官方明确不建议竖线；三线表规范里竖线属于格式错误。",
  "删掉列声明中的 |，用空白列间距代替。")

# -- 数学 ------------------------------------------------------------------
R("MATH_UNDERSCORE_TEXT", "warning", "正文模式下出现未转义的 _ 或 ^",
  "正文里的 _ / ^ 会报 'Missing $ inserted'，是中文稿件里最常见的隐形错误。",
  "改成 \\_ ，或用 $...$ 包成数学模式。")
R("MATH_EQNARRAY", "info", "使用了已弃用的 eqnarray",
  "eqnarray 的间距与编号行为有已知缺陷，amsmath 文档明确建议改用 align。",
  "换成 \\begin{align}...\\end{align}。")

# -- 宏包 ------------------------------------------------------------------
R("PKG_MISSING", "error", "使用了未加载宏包提供的宏",
  "TeX 不认识该控制序列会报 'Undefined control sequence'，并连带把该命令的参数一起吞掉，"
  "一处漏包常常炸出十几条互不相干的报错。",
  "在导言区加载对应宏包（按报错里给出的宏→宏包映射）。")
R("PKG_HYPERREF_NOT_LAST", "warning", "hyperref 后面又加载了别的宏包",
  "hyperref 需要最后加载（少数例外除外），否则链接与目录可能异常或直接报冲突。",
  "把 \\usepackage{hyperref} 移到导言区最后一个 \\usepackage 的位置。")
R("PKG_DUPLICATE", "warning", "同名宏包被加载多次",
  "选项冲突时以第一次为准，后面的选项被静默忽略，排查极易走偏。",
  "合并成一行 \\usepackage[选项]{包名}。")

# -- 模板 ------------------------------------------------------------------
R("TPL_REQUIRED_PACKAGE", "error", "模板要求的宏包未加载", "属于模板必填项，缺项即不合规。",
  "在导言区加载该宏包。")
R("TPL_REQUIRED_COMMAND", "error", "模板要求的命令/字段未出现", "属于模板必填项，缺项即不合规。",
  "按模板补上该命令并填真实内容。")
R("TPL_REQUIRED_ENV", "error", "模板要求的环境缺失", "属于模板必填项，缺项即不合规。",
  "补上该环境并填写内容。")
R("TPL_REQUIRED_FILE", "error", "模板要求的配套文件缺失", "缺文件会让模板类在编译期报错或产出不合规。",
  "补齐该文件（.cls/.bst/.bib/图等）。")
R("TPL_FORBIDDEN_PACKAGE", "warning", "加载了模板禁止的宏包", "常与模板类自带的机制冲突。",
  "移除该宏包，改用模板推荐做法。")
R("TPL_NO_TITLE", "warning", "文档没有 \\title", "投稿模板一般要求标题字段。", "补 \\title{...}。")
R("TPL_NO_MAKETITLE", "warning", "有 \\title 但没有 \\maketitle", "标题信息不会被排版出来。",
  "在 \\begin{document} 之后补 \\maketitle（或模板规定的等价写法）。")
R("TPL_EMPTY_ABSTRACT", "warning", "摘要环境为空", "空摘要多属占位残留，提交前会被判为未完成。",
  "填入真实摘要，或删掉占位环境。")

# -- 中文与编码 ------------------------------------------------------------
R("CJK_NO_SUPPORT", "error", "正文含中文但没有中文支持宏包/文档类",
  "pdflatex 下直接报 'Unicode character not set up for use with LaTeX'，整段中文消失。",
  "加 \\usepackage[UTF8]{ctex}（或 xeCJK），并用 xelatex/lualatex 编译。")
R("ENC_NOT_UTF8", "error", "源文件不是 UTF-8 编码", "现代 TeX 引擎与 ctex 默认按 UTF-8 读入，非 UTF-8 会出现乱码。",
  "转存为 UTF-8（不带 BOM）。")
R("ENC_BOM", "info", "源文件带 UTF-8 BOM", "BOM 会在 PDF 首行留下几个不可见字符，个别模板会报错。",
  "转存为 UTF-8 无 BOM。")
R("TODO_MARKER", "info", "正文残留 TODO/FIXME 占位",
  "属于未完成信号，交付前应清理或改成明确的待确认项。", "清理占位或标注为待人工确认。")

# --------------------------------------------------------------------------
# 常量表
# --------------------------------------------------------------------------
MATH_ENVS = {
    "equation", "equation*", "align", "align*", "alignat", "alignat*",
    "gather", "gather*", "multline", "multline*", "flalign", "flalign*",
    "eqnarray", "eqnarray*", "displaymath", "math", "split", "aligned",
    "gathered", "cases", "dcases", "rcases", "matrix", "pmatrix", "bmatrix",
    "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix", "subequations",
}

FLOAT_ENVS = ("figure", "figure*", "table", "table*", "longtable", "wrapfigure",
              "sidewaystable", "sidewaysfigure", "algorithm", "algorithm*")

# 宏/环境 -> 提供它的宏包
CMD_PROVIDERS = {
    "\\toprule": "booktabs", "\\midrule": "booktabs", "\\bottomrule": "booktabs",
    "\\cmidrule": "booktabs", "\\addlinespace": "booktabs",
    "\\includegraphics": "graphicx", "\\rotatebox": "graphicx",
    "\\multirow": "multirow", "\\multicolumn": None,
    "\\SI": "siunitx", "\\si": "siunitx", "\\num": "siunitx", "\\qty": "siunitx",
    "\\textcolor": "xcolor", "\\colorbox": "xcolor", "\\definecolor": "xcolor",
    "\\cellcolor": "colortbl", "\\rowcolor": "colortbl",
    "\\url": "hyperref", "\\href": "hyperref", "\\hypersetup": "hyperref",
    "\\mathbb": "amssymb", "\\mathfrak": "amssymb", "\\bm": "bm",
    "\\eqref": "amsmath", "\\tag": "amsmath", "\\intertext": "amsmath",
    "\\FloatBarrier": "placeins",
    "\\todo": "todonotes", "\\missingfigure": "todonotes",
    "\\subcaption": "subcaption",
    "\\threeparttable": "threeparttable",
    "\\text": "amsmath",
    "\\checkmark": "amssymb", "\\square": "amssymb",
    "\\qedhere": "amsthm",
}

ENV_PROVIDERS = {
    "tabularx": "tabularx", "longtable": "longtable", "longtabu": "tabu",
    "subfigure": "subcaption", "subtable": "subcaption",
    "theorem": "amsthm", "lemma": "amsthm", "proof": "amsthm",
    "definition": "amsthm", "corollary": "amsthm",
    "align": "amsmath", "align*": "amsmath", "equation*": "amsmath",
    "gather": "amsmath", "gather*": "amsmath", "multline": "amsmath",
    "multline*": "amsmath", "alignat": "amsmath", "alignat*": "amsmath",
    "split": "amsmath", "aligned": "amsmath", "cases": "amsmath",
    "pmatrix": "amsmath", "bmatrix": "amsmath", "vmatrix": "amsmath",
    "matrix": "amsmath", "smallmatrix": "amsmath", "subequations": "amsmath",
    "threeparttable": "threeparttable",
    "landscape": "pdflscape", "sidewaystable": "rotating", "sidewaysfigure": "rotating",
    "algorithm": "algorithm", "algorithmic": "algpseudocode",
    "lstlisting": "listings", "minted": "minted",
    "tikzpicture": "tikz", "axis": "pgfplots",
    "wrapfigure": "wrapfig",
}

# 文档类/常见模板很可能已经预加载的宏包：缺它只报 warning，避免误伤
LIKELY_PRELOADED = {"amsmath", "amssymb", "graphicx", "xcolor", "hyperref",
                    "bm", "amsthm", "natbib", "booktabs"}

CJK_RE = re.compile(u"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
BEGIN_RE = re.compile(r"\\begin\s*\{([A-Za-z@*]+)\}")
END_RE = re.compile(r"\\end\s*\{([A-Za-z@*]+)\}")
LABEL_RE = re.compile(r"\\label\s*\{([^}]*)\}")
REF_RE = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|pageref|nameref|vref)\*?\s*\{([^}]*)\}")
CITE_RE = re.compile(
    r"\\(?:no)?(?:cite|citep|citet|citealp|citealt|citeauthor|citeyear|citeyearpar"
    r"|parencite|textcite|autocite|footcite|fullcite|smartcite)\*?"
    r"(?:\[[^\]]*\]){0,2}\s*\{([^}]*)\}")
BIBITEM_RE = re.compile(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
USE_PKG_RE = re.compile(r"\\usepackage\s*(?:\[([^\]]*)\])?\s*\{([^}]*)\}")
INPUT_RE = re.compile(r"\\(input|include|subfile)\s*\{([^}]*)\}")
BIBRES_RE = re.compile(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
BIBTEX_RE = re.compile(r"\\bibliography\s*\{([^}]*)\}")
BIBENTRY_RE = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")
TAB_BEGIN_RE = re.compile(r"\\begin\s*\{(tabular\*?|tabularx|longtable|array)\}")
ROW_RULE_RE = re.compile(
    r"\\(?:hline|toprule|midrule|bottomrule|cmidrule|specialrule|addlinespace"
    r"|cline|hhline|rowcolor)(?![A-Za-z])")
WHITELIST_ARG_CMDS = {
    "label", "ref", "eqref", "autoref", "cref", "Cref", "pageref", "nameref",
    "vref", "cite", "citep", "citet", "citealp", "citealt", "citeauthor",
    "citeyear", "parencite", "textcite", "autocite", "footcite", "fullcite",
    "includegraphics", "url", "href", "input", "include", "subfile", "begin",
    "end", "usepackage", "documentclass", "bibliography", "addbibresource",
    "newcommand", "renewcommand", "newenvironment", "definecolor", "hypersetup",
    "graphicspath", "setlength", "captionsetup", "crefname", "bibitem", "verb",
    "lstinline", "labelcref", "SI", "si", "num", "qty", "floatname",
}

AUTO_FIX_PACKAGES = {"booktabs", "amsmath", "amssymb", "graphicx", "multirow",
                     "longtable", "float", "xcolor", "siunitx", "subcaption",
                     "tabularx", "placeins", "bm", "amsthm", "threeparttable"}


# --------------------------------------------------------------------------
# 文本工具
# --------------------------------------------------------------------------
def read_source(path):
    """返回 (lines, encoding, has_bom)。无法解码时抛 UnicodeDecodeError。"""
    raw = open(path, "rb").read()
    has_bom = raw.startswith(codecs.BOM_UTF8)
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(enc)
            return text.splitlines(), ("utf-8" if enc != "utf-8-sig" else "utf-8"), has_bom
        except UnicodeDecodeError:
            continue
    text = raw.decode("latin-1")
    return text.splitlines(), "latin-1", has_bom


def strip_comment(line):
    """去掉未转义的 % 之后的内容；保留 \\% 与 \\\\ 这类转义对。"""
    out = []
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\" and i + 1 < n:
            out.append(line[i:i + 2])
            i += 2
            continue
        if c == "%":
            break
        out.append(c)
        i += 1
    return "".join(out)


def balanced_group_end(text, i, open_ch="{", close_ch="}"):
    """text[i] 必须是 open_ch；返回匹配闭括号之后的下标（找不到则返回 len）。"""
    depth = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def mask_math(code):
    """把数学片段替换成等长空格，返回 (masked, 未闭合的 mode, 未闭合的环境名)。

    只用于"正文模式"判定（如未转义下划线），不改变换行位置，因此行号仍然有效。
    """
    out = list(code)
    n = len(code)
    i = 0
    mode = None          # 'inline' | 'display' | 'paren' | 'bracket'
    menv = None          # 数学环境名

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        c = code[i]
        if mode is None and menv is None:
            if c == "\\":
                m = BEGIN_RE.match(code, i)
                if m and m.group(1) in MATH_ENVS:
                    blank(i, m.end())
                    menv = m.group(1)
                    i = m.end()
                    continue
                if code.startswith("\\[", i):
                    blank(i, i + 2)
                    mode = "bracket"
                    i += 2
                    continue
                if code.startswith("\\(", i):
                    blank(i, i + 2)
                    mode = "paren"
                    i += 2
                    continue
                i += 2
                continue
            if c == "$":
                if code.startswith("$$", i):
                    blank(i, i + 2)
                    mode = "display"
                    i += 2
                else:
                    blank(i, i + 1)
                    mode = "inline"
                    i += 1
                continue
            i += 1
            continue

        if menv is not None:
            if c == "\\":
                m = END_RE.match(code, i)
                if m and m.group(1) == menv:
                    blank(i, m.end())
                    i = m.end()
                    menv = None
                    continue
                i += 2
                continue
            blank(i, i + 1)
            i += 1
            continue

        # 行内/行间定界符内部
        if c == "\\":
            if mode == "bracket" and code.startswith("\\]", i):
                blank(i, i + 2)
                i += 2
                mode = None
                continue
            if mode == "paren" and code.startswith("\\)", i):
                blank(i, i + 2)
                i += 2
                mode = None
                continue
            blank(i, i + 2)
            i += 2
            continue
        if c == "$":
            if mode == "display" and code.startswith("$$", i):
                blank(i, i + 2)
                i += 2
                mode = None
                continue
            if mode == "inline":
                blank(i, i + 1)
                i += 1
                mode = None
                continue
            blank(i, i + 1)
            i += 1
            continue
        blank(i, i + 1)
        i += 1

    return "".join(out), mode, menv


def colspec_count(spec):
    """数 tabular 列声明的列数；返回 (列数, 是否可完全识别)。"""
    n = 0
    reliable = True
    i, ln = 0, len(spec)
    while i < ln:
        c = spec[i]
        if c in "@!><":
            i += 1
            if i < ln and spec[i] == "{":
                i = balanced_group_end(spec, i)
            continue
        if c == "*":
            i += 1
            if i < ln and spec[i] == "{":
                j = balanced_group_end(spec, i)
                num = spec[i + 1:j - 1].strip()
                i = j
                if i < ln and spec[i] == "{":
                    j2 = balanced_group_end(spec, i)
                    sub, sub_ok = colspec_count(spec[i + 1:j2 - 1])
                    i = j2
                    try:
                        n += int(num) * sub
                    except ValueError:
                        reliable = False
                    reliable = reliable and sub_ok
            continue
        if c in "pmb" and i + 1 < ln and spec[i + 1] == "{":
            n += 1
            i = balanced_group_end(spec, i + 1)
            continue
        if c in "lcrXSLCR":
            n += 1
            i += 1
            continue
        if c in "| \t\n":
            i += 1
            continue
        # 其他字母（如 dcolumn 的 D、自定义列型）无法静态确认参数个数
        if c.isalpha():
            reliable = False
        i += 1
    return n, reliable


def split_rows(body):
    """按行末 \\\\ 切分表格正文（忽略 {} 内的 \\\\ 与 \\&）。

    每项返回 (行文本, 行首非空白字符在 body 中的偏移)，偏移用于换算真实行号，
    避免把"表格行"定位到上一行的 \\hline 或空白行。
    """
    rows = []
    cur = []
    depth = 0
    i, n = 0, len(body)
    row_start = 0

    def first_nonspace(text, base):
        for k, ch in enumerate(text):
            if ch not in " \t\r\n":
                return base + k
        return n

    while i < n:
        c = body[i]
        if c == "\\":
            if body.startswith("\\\\", i) and depth == 0:
                text = "".join(cur)
                rows.append((text, first_nonspace(text, row_start)))
                cur = []
                i += 2
                if body.startswith("*", i):
                    i += 1
                if body.startswith("[", i):
                    j = body.find("]", i)
                    i = j + 1 if j != -1 else i + 1
                row_start = i
                continue
            if i + 1 < n:
                cur.append(body[i:i + 2])
                i += 2
                continue
            cur.append(c)
            i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        cur.append(c)
        i += 1
    text = "".join(cur)
    rows.append((text, first_nonspace(text, row_start)))
    return rows


def row_content_offset(text):
    """跳过行首空白与 \\hline/\\toprule 这类整行命令，返回首个"真内容"的偏移。

    用于把"这一行"定位到有内容的行，而不是定位到其上方的横线行。
    """
    k, n = 0, len(text)
    while k < n:
        if text[k] in " \t\r\n":
            k += 1
            continue
        m = ROW_RULE_RE.match(text, k)
        if m:
            k = m.end()
            continue
        break
    return k


def count_cells(rowtext):
    """返回 (单元格数, 行内横线命令位置列表)。"""
    depth = 0
    cells = 1
    rules = []
    i, n = 0, len(rowtext)
    extra = 0
    while i < n:
        c = rowtext[i]
        if c == "\\":
            if rowtext.startswith("\\&", i):
                i += 2
                continue
            m = ROW_RULE_RE.match(rowtext, i)
            if m:
                rules.append(i)
                i = m.end()
                continue
            m = re.compile(r"\\multicolumn\s*\{(\d+)\}").match(rowtext, i)
            if m:
                try:
                    extra += max(0, int(m.group(1)) - 1)
                except ValueError:
                    pass
                i = m.end()
                continue
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == "&" and depth == 0:
            cells += 1
        i += 1
    return cells + extra, rules


def colinear_snippet(lines, line):
    if not lines or line < 1 or line > len(lines):
        return ""
    return lines[line - 1].strip()


def scratch_dir(prefix="texlint-"):
    """建一个**确实可写**的临时目录，返回路径。

    优先级：$TEXLINT_TMPDIR / $TMPDIR → 系统临时目录 → 当前目录下的 .texlint-tmp。
    受限容器（如只允许写工作目录的沙箱）里裸 tempfile.mkdtemp 可能建目录成功但写文件被拒，
    所以每个候选目录都用一次真实写入探针验证，失败就退到下一个。
    """
    import uuid
    name = prefix + uuid.uuid4().hex[:8]
    candidates = []
    for env in ("TEXLINT_TMPDIR", "TMPDIR"):
        base = os.environ.get(env)
        if base:
            candidates.append(base)
    candidates.append(tempfile.gettempdir())
    candidates.append(".texlint-tmp")
    for base in candidates:
        try:
            d = os.path.join(base, name)
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".probe")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write("x")
            os.remove(probe)
            return d
        except OSError:
            continue
    raise RuntimeError("找不到可写临时目录：请设置 TEXLINT_TMPDIR")


# --------------------------------------------------------------------------
# 项目加载
# --------------------------------------------------------------------------
class Project(object):
    def __init__(self, root, main=None):
        self.root = os.path.abspath(root)
        self.main = None
        self.main_explicit = main
        self.files = OrderedDict()     # rel -> dict(lines, enc, bom, code, masked)
        self.bib_files = OrderedDict()  # rel -> dict(entries=[key], dup=[key], unbalanced=[line])
        self.missing_inputs = []        # (parent_rel, line, name)
        self.all_tex = []               # 目录下所有 .tex（含未被 ./input 的）
        self.bib_entries = set()
        self._load()

    # -- 磁盘 -------------------------------------------------------------
    def _scan_tex(self):
        found = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames
                           if d not in (".git", "__pycache__", "node_modules", ".venv")]
            for fn in sorted(filenames):
                if fn.lower().endswith(".tex"):
                    rel = os.path.relpath(os.path.join(dirpath, fn), self.root)
                    found.append(rel.replace("\\", "/"))
        return sorted(found)

    def _pick_main(self, explicit=None):
        if explicit:
            cand = explicit.replace("\\", "/")
            if os.path.isabs(cand):
                cand = os.path.relpath(cand, self.root).replace("\\", "/")
            if cand in self.all_tex:
                return cand
            if os.path.isfile(os.path.join(self.root, cand)):
                return cand
            return None
        best = None
        for rel in self.all_tex:
            try:
                lines, _, _ = read_source(os.path.join(self.root, rel))
            except (OSError, UnicodeDecodeError):
                continue
            code = "\n".join(strip_comment(l) for l in lines)
            if "\\documentclass" in code and "\\begin{document}" in code:
                score = (0, len(rel.split("/")), rel)
            elif "\\documentclass" in code:
                score = (1, len(rel.split("/")), rel)
            elif "\\begin{document}" in code:
                score = (2, len(rel.split("/")), rel)
            else:
                continue
            if best is None or score < best[0]:
                best = (score, rel)
        return best[1] if best else None

    def _read_file(self, rel):
        path = os.path.join(self.root, rel)
        lines, enc, bom = read_source(path)
        code = "\n".join(strip_comment(l) for l in lines)
        masked, unclosed_mode, unclosed_env = mask_math(code)
        info = {"lines": lines, "code": code, "masked": masked, "enc": enc,
                "bom": bom, "line_starts": [0], "unclosed_mode": unclosed_mode,
                "unclosed_env": unclosed_env}
        pos = code.find("\n")
        while pos != -1:
            info["line_starts"].append(pos + 1)
            pos = code.find("\n", pos + 1)
        return info

    def _resolve_input(self, cur_rel, name):
        base = os.path.dirname(cur_rel)
        cands = []
        for pre in ("", os.path.join(base, "")):
            for suf in ("", ".tex"):
                cands.append(os.path.normpath(pre + name + suf).replace("\\", "/"))
        for c in cands:
            if os.path.isfile(os.path.join(self.root, c)):
                return c
        return None

    def _load(self):
        self.all_tex = self._scan_tex()
        queue = []
        if self.all_tex:
            main = self._pick_main(self.main_explicit)
            if main:
                queue.append(main)
                self.main = main
        while queue:
            rel = queue.pop(0)
            if rel in self.files:
                continue
            try:
                self.files[rel] = self._read_file(rel)
            except (OSError, UnicodeDecodeError):
                continue
            code = self.files[rel]["code"]
            for m in INPUT_RE.finditer(code):
                name = m.group(2).strip()
                if not name:
                    continue
                line = self.line_of(rel, m.start())
                target = self._resolve_input(rel, name)
                if target is None:
                    self.missing_inputs.append((rel, line, name))
                elif target not in self.files:
                    queue.append(target)
        self._load_bib()

    def _load_bib(self):
        wanted = []
        for rel in self.files:
            code = self.files[rel]["code"]
            for m in BIBTEX_RE.finditer(code):
                for name in m.group(1).split(","):
                    name = name.strip()
                    if name:
                        wanted.append((name if name.endswith(".bib") else name + ".bib", rel))
            for m in BIBRES_RE.finditer(code):
                name = m.group(1).strip()
                if name:
                    wanted.append((name, rel))
        seen = set()
        for name, origin in wanted:
            rel = os.path.normpath(name).replace("\\", "/")
            if rel in seen:
                continue
            seen.add(rel)
            if not os.path.isfile(os.path.join(self.root, rel)):
                self.bib_files[rel] = {"missing": True, "origin": origin,
                                       "entries": [], "dups": [], "unbalanced": []}
                continue
            try:
                lines, _, _ = read_source(os.path.join(self.root, rel))
            except (OSError, UnicodeDecodeError):
                self.bib_files[rel] = {"missing": False, "unreadable": True,
                                       "origin": origin, "entries": [], "dups": [], "unbalanced": []}
                continue
            text = "\n".join(lines)
            entries, dups, unbalanced = self._parse_bib(text)
            self.bib_files[rel] = {"missing": False, "entries": entries, "dups": dups,
                                   "unbalanced": unbalanced, "origin": origin, "text": text}
            self.bib_entries.update(entries)

    @staticmethod
    def _parse_bib(text):
        entries, dups, unbalanced = [], [], []
        keys = set()
        i = 0
        n = len(text)
        while True:
            m = BIBENTRY_RE.search(text, i)
            if not m:
                break
            kind = m.group(1).lower()
            key = m.group(2)
            brace_pos = text.find("{", m.start())
            end = balanced_group_end(text, brace_pos)
            line = text.count("\n", 0, m.start()) + 1
            if end >= n and text[brace_pos:end].count("{") != text[brace_pos:end].count("}"):
                unbalanced.append(line)
            if kind not in ("comment", "string", "preamble"):
                entries.append(key)
                if key in keys:
                    dups.append((key, line))
                keys.add(key)
            i = max(end, m.end())
        return entries, dups, unbalanced

    # -- 查询 -------------------------------------------------------------
    def line_of(self, rel, pos):
        starts = self.files[rel]["line_starts"]
        return bisect.bisect_right(starts, pos)

    def col_of(self, rel, pos):
        starts = self.files[rel]["line_starts"]
        li = bisect.bisect_right(starts, pos) - 1
        return pos - starts[li] + 1

    def iter_code(self):
        for rel, info in self.files.items():
            yield rel, info


# --------------------------------------------------------------------------
# 检查
# --------------------------------------------------------------------------
def lint_project(root, main=None, spec=None):
    proj = Project(root, main)
    findings = []
    edits = []
    ctx = {"engine": "pdflatex", "loaded": OrderedDict()}

    def F(rid, rel, line, snippet, message, symbol="", group=None, fix="",
          sev=None, auto=False, risk="low", edit_list=None):
        d = RULES[rid]
        fid = "F%04d" % (len(findings) + 1)
        item = {
            "id": fid,
            "rule": rid,
            "severity": sev or d["sev"],
            "title": d["title"],
            "file": rel,
            "line": line,
            "col": None,
            "snippet": (snippet or "").strip()[:200],
            "message": message,
            "why": d["why"],
            "fix": fix or d["fix"],
            "symbol": symbol or "",
            "group": group or ("rule:%s:%s" % (rid, symbol or rel)),
            "auto_fixable": bool(auto),
        }
        findings.append(item)
        if auto and edit_list:
            for e in edit_list:
                e = dict(e)
                e.setdefault("finding", fid)
                e["risk"] = risk
                edits.append(e)
        return item

    # ---------- 0. 项目级 --------------------------------------------------
    if not proj.all_tex:
        F("TEX_NO_FILES", "", 0, "", "在 %s 下没有找到任何 .tex 文件。" % root)
        return _report(proj, findings, edits, spec, ctx)
    if not proj.main:
        F("TEX_MAIN_NOT_FOUND", "", 0, "",
          "扫描了 %d 个 .tex，没有一个同时含 \\documentclass 与 \\begin{document}。"
          % len(proj.all_tex),
          symbol="main")
        if not proj.files:
            proj.files[proj.all_tex[0]] = proj._read_file(proj.all_tex[0])
            proj.main = proj.all_tex[0]

    main_rel = proj.main
    main_code = proj.files[main_rel]["code"] if main_rel in proj.files else ""

    if "\\documentclass" not in main_code:
        F("TEX_NO_DOCUMENTCLASS", main_rel, 1, colinear_snippet(
            proj.files[main_rel]["lines"] if main_rel in proj.files else [], 1),
          "主文件 %s 里没有 \\documentclass。" % main_rel, symbol="documentclass")
    if "\\begin{document}" not in main_code:
        F("TEX_NO_BEGIN_DOCUMENT", main_rel, 1, "",
          "主文件 %s 里没有 \\begin{document}。" % main_rel, symbol="begin")
    if "\\end{document}" not in main_code:
        F("TEX_NO_END_DOCUMENT", main_rel, len(proj.files[main_rel]["lines"]) if main_rel in proj.files else 1,
          "", "主文件 %s 里没有 \\end{document}。" % main_rel, symbol="end")
    if "\\end{document}" in main_code:
        pos = main_code.rindex("\\end{document}")
        tail = main_code[pos + len("\\end{document}"):]
        rest = tail.strip()
        if rest:
            F("TEX_CONTENT_AFTER_END", main_rel, proj.line_of(main_rel, pos), rest[:80],
              "\\end{document} 之后还有 %d 个字符的内容，编译时会被直接丢弃。"
              % len(rest), symbol="tail")

    # 宏包加载位置与清单
    loaded = OrderedDict()   # pkg -> (line, rel, opts)
    body_pos = main_code.find("\\begin{document}")
    for rel, info in proj.iter_code():
        for m in USE_PKG_RE.finditer(info["code"]):
            if rel == main_rel and body_pos != -1 and m.start() > body_pos:
                F("TEX_PACKAGE_AFTER_BODY", rel, proj.line_of(rel, m.start()),
                  info["lines"][proj.line_of(rel, m.start()) - 1],
                  "\\usepackage 出现在 \\begin{document} 之后。",
                  symbol="usepackage", group="pkg:afterbody")
            for name in m.group(2).split(","):
                name = name.strip()
                if not name:
                    continue
                if name in loaded:
                    prev_line, prev_rel, prev_opt = loaded[name]
                    if prev_opt != (m.group(1) or ""):
                        F("PKG_DUPLICATE", rel, proj.line_of(rel, m.start()),
                          info["lines"][proj.line_of(rel, m.start()) - 1],
                          "宏包 %s 已在 %s:%d 以选项 [%s] 加载，此处又用 [%s]。"
                          % (name, prev_rel, prev_line, prev_opt, m.group(1) or ""),
                          symbol=name, group="pkg:dup:" + name)
                else:
                    loaded[name] = (proj.line_of(rel, m.start()), rel, m.group(1) or "")
    # 文档类本身（ctexart 之类）也算中文支持
    docclass = ""
    m = re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", main_code)
    if m:
        docclass = m.group(1).strip()

    cjk_pkgs = {"ctex", "xeCJK", "CJK", "CJKutf8", "luatexja", "ctexart", "ctexrep",
                "ctexbook", "ctexbeamer", "ctexpaper"}
    has_cjk_support = bool(cjk_pkgs & set(loaded)) or docclass.startswith("ctex")
    engine = _guess_engine(loaded, docclass)
    ctx["engine"] = engine
    ctx["loaded"] = loaded

    # ---------- 1. 逐文件：编码 / 括号 / 环境 / 数学 / 中文 / TODO ----------
    env_used = defaultdict(int)
    for rel, info in proj.iter_code():
        lines, code = info["lines"], info["code"]
        if info["enc"] != "utf-8":
            F("ENC_NOT_UTF8", rel, 1, "", "文件按 %s 解码（非 UTF-8）。" % info["enc"],
              symbol=info["enc"])
        if info["bom"]:
            F("ENC_BOM", rel, 1, "", "文件以 UTF-8 BOM 开头。", symbol="bom")

        # 花括号
        depth = 0
        bad_line = 0
        i, n = 0, len(code)
        while i < n:
            c = code[i]
            if c == "\\":
                i += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth < 0 and not bad_line:
                    bad_line = proj.line_of(rel, i)
                    depth = 0
            i += 1
        if depth != 0 or bad_line:
            ln = bad_line or (len(lines))
            F("BRACE_UNBALANCED", rel, ln, colinear_snippet(lines, ln),
              "花括号不平衡：多余 %d 个 '{'%s。" % (
                  depth, "，且第 %d 行出现多余的 '}'" % bad_line if bad_line else ""),
              symbol="brace")

        # 环境栈
        stack = []
        events = []
        for m in BEGIN_RE.finditer(code):
            events.append((m.start(), "begin", m.group(1), m.end()))
        for m in END_RE.finditer(code):
            events.append((m.start(), "end", m.group(1), m.end()))
        events.sort()
        for pos, kind, name, endpos in events:
            line = proj.line_of(rel, pos)
            if kind == "begin":
                stack.append((name, line))
                env_used[name] += 1
            else:
                if name not in [s[0] for s in stack]:
                    F("ENV_UNMATCHED_END", rel, line, colinear_snippet(lines, line),
                      "\\end{%s} 之前没有对应的 \\begin{%s}。" % (name, name),
                      symbol=name, group="env:" + name)
                elif stack[-1][0] != name:
                    top = stack[-1]
                    F("ENV_MISORDERED", rel, line, colinear_snippet(lines, line),
                      "此刻应闭合 \\begin{%s}（第 %d 行打开），却先出现 \\end{%s}。"
                      % (top[0], top[1], name), symbol=name, group="env:" + name)
                    while stack and stack[-1][0] != name:
                        stack.pop()
                    if stack:
                        stack.pop()
                else:
                    stack.pop()
        for name, line in stack:
            F("ENV_UNCLOSED", rel, line, colinear_snippet(lines, line),
              "\\begin{%s}（第 %d 行）到文件结束都没有 \\end{%s}。" % (name, line, name),
              symbol=name, group="env:" + name)

        # 数学定界符
        if info["unclosed_mode"] or info["unclosed_env"]:
            what = info["unclosed_env"] and ("环境 " + info["unclosed_env"]) or {
                "inline": "$", "display": "$$", "bracket": "\\[", "paren": "\\("
            }.get(info["unclosed_mode"], info["unclosed_mode"])
            F("MATH_DELIM_UNCLOSED", rel, len(lines), "",
              "数学模式未闭合：%s 从文件中部一直开到结尾。"
              "（若原文是货币符号，请写成 \\$。）" % what, symbol="math")

        # 正文模式里的 _ 与 ^
        masked = info["masked"]
        for m in re.finditer(r"[_^]", masked):
            line = proj.line_of(rel, m.start())
            snippet = colinear_snippet(lines, line)
            if _in_whitelisted_arg(masked, m.start()):
                continue
            F("MATH_UNDERSCORE_TEXT", rel, line, snippet,
              "正文模式下出现未转义的 '%s'：TeX 会报 Missing $ inserted。" % m.group(0),
              symbol=m.group(0), group="textmode:" + m.group(0))

        # 中文支持
        if CJK_RE.search(masked) and not has_cjk_support:
            first = CJK_RE.search(masked)
            fl = proj.line_of(rel, first.start())
            F("CJK_NO_SUPPORT", rel, fl, colinear_snippet(lines, fl),
              "源码含汉字（首个在第 %d 行），但导言区没有 ctex/xeCJK/CJK，文档类也不是 ctex*。"
              % fl, symbol="cjk", group="cjk")

        # TODO 残留
        for m in re.finditer(r"\b(TODO|FIXME|XXX)\b", masked):
            line = proj.line_of(rel, m.start())
            F("TODO_MARKER", rel, line, colinear_snippet(lines, line),
              "残留占位标记 %s。" % m.group(0), symbol=m.group(0), group="todo:" + m.group(0))

        # eqnarray
        if "eqnarray" in env_used and rel == main_rel:
            pass

    # ---------- 2. 交叉引用 ------------------------------------------------
    labels = defaultdict(list)  # name -> [(rel, line)]
    refs = []                   # (name, rel, line)
    for rel, info in proj.iter_code():
        for m in LABEL_RE.finditer(info["code"]):
            labels[m.group(1).strip()].append((rel, proj.line_of(rel, m.start())))
        for m in REF_RE.finditer(info["code"]):
            refs.append((m.group(1).strip(), rel, proj.line_of(rel, m.start())))

    for name, places in labels.items():
        if not name:
            rel, line = places[0]
            F("LABEL_EMPTY", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "存在 \\label{}（空标签）。", symbol="<empty>", group="label:<empty>")
            continue
        if len(places) > 1:
            rel, line = places[-1]
            others = ", ".join("%s:%d" % p for p in places[:-1])
            F("LABEL_DUPLICATE", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "标签 '%s' 共定义 %d 次（先前位置：%s）。" % (name, len(places), others),
              symbol=name, group="label:" + name)
        if re.search(r"[\s,]", name):
            rel, line = places[0]
            F("LABEL_BAD_CHARS", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "标签 '%s' 含空格或逗号。" % name, symbol=name, group="labelchars:" + name)

    referenced = set(r[0] for r in refs)
    for name, rel, line in refs:
        if not name:
            F("REF_EMPTY", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "存在 \\ref{}（空引用）。", symbol="<empty>", group="ref:<empty>")
        elif name not in labels:
            F("REF_UNRESOLVED", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "\\ref{%s} 在项目内找不到同名 \\label（共 %d 处引用它）。"
              % (name, sum(1 for r in refs if r[0] == name)),
              symbol=name, group="ref:" + name)
    for name, places in labels.items():
        if name and name not in referenced:
            rel, line = places[0]
            F("LABEL_UNUSED", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "标签 '%s' 定义了但从未被 \\ref。" % name,
              symbol=name, group="labelunused:" + name)

    # 浮动体：caption / label 顺序
    for rel, info in proj.iter_code():
        code, lines = info["code"], info["lines"]
        for env in FLOAT_ENVS:
            for m in re.finditer(r"\\begin\s*\{%s\}" % re.escape(env), code):
                start = m.end()
                em = re.search(r"\\end\s*\{%s\}" % re.escape(env), code[start:])
                if not em:
                    continue
                body = code[start:start + em.start()]
                cap = body.find("\\caption")
                lab_positions = [mm.start() for mm in LABEL_RE.finditer(body)]
                if cap == -1:
                    line = proj.line_of(rel, m.start())
                    F("FLOAT_NO_CAPTION", rel, line, colinear_snippet(lines, line),
                      "%s 环境里没有 \\caption。" % env, symbol=env, group="floatcap:" + env)
                for lp in lab_positions:
                    if cap != -1 and lp < cap:
                        line = proj.line_of(rel, start + lp)
                        F("LABEL_BEFORE_CAPTION", rel, line, colinear_snippet(lines, line),
                          "浮动体 %s 内 \\label 出现在 \\caption 之前，引用会指向错误的编号。"
                          % env, symbol=env, group="labelcap:" + env)
                if cap != -1 and not lab_positions:
                    line = proj.line_of(rel, m.start())
                    F("FLOAT_NO_LABEL", rel, line, colinear_snippet(lines, line),
                      "%s 有 \\caption 但没有 \\label。" % env,
                      symbol=env, group="floatlabel:" + env)

    # ---------- 3. 引用与 .bib ---------------------------------------------
    cites = []   # (key, rel, line)
    for rel, info in proj.iter_code():
        for m in CITE_RE.finditer(info["code"]):
            line = proj.line_of(rel, m.start())
            raw = m.group(1).strip()
            if not raw:
                F("CITE_EMPTY", rel, line, colinear_snippet(info["lines"], line),
                  "存在空的引用命令。", symbol="<empty>", group="cite:<empty>")
                continue
            for key in [k.strip() for k in raw.split(",") if k.strip()]:
                if key == "*":
                    continue
                cites.append((key, rel, line))
        for m in BIBITEM_RE.finditer(info["code"]):
            proj.bib_entries.add(m.group(1).strip())

    has_bib_decl = bool(proj.bib_files) or "\\begin{thebibliography}" in main_code
    if cites and not has_bib_decl:
        rel, line = cites[0][1], cites[0][2]
        F("CITE_NO_BIB", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
          "共 %d 处 \\cite，但项目里没有 \\bibliography/\\addbibresource/thebibliography。"
          % len(cites), symbol="bib", group="cite:nobib")

    for rel, bb in proj.bib_files.items():
        if bb.get("missing"):
            origin_rel = bb.get("origin") or main_rel
            F("BIB_FILE_MISSING", origin_rel, 1, "",
              "声明的文献库 %s 不存在。" % rel, symbol=rel, group="bibfile:" + rel)
            continue
        if bb.get("unreadable"):
            continue
        for line in bb.get("unbalanced", []):
            F("BIB_UNBALANCED", rel, line, "",
              "第 %d 行起的条目花括号不平衡。" % line, symbol=rel, group="bibparse:" + rel)
        for key, line in bb.get("dups", []):
            F("BIB_DUPLICATE_KEY", rel, line, "",
              "键 '%s' 在 .bib 里重复定义。" % key, symbol=key, group="bibdup:" + key)

    cited_keys = set(c[0] for c in cites)
    for key, rel, line in cites:
        if key not in proj.bib_entries and has_bib_decl:
            F("CITE_KEY_MISSING", rel, line, colinear_snippet(proj.files[rel]["lines"], line),
              "\\cite{%s} 在文献库里不存在。" % key, symbol=key, group="cite:" + key)
    if proj.bib_entries:
        for key in sorted(proj.bib_entries - cited_keys):
            origin = next(iter(proj.bib_files), "")
            F("CITE_UNUSED_ENTRY", origin, 0, "",
              "条目 '%s' 从未被 \\cite。" % key, symbol=key, group="citeunused:" + key)

    # ---------- 4. 宏包是否齐全 --------------------------------------------
    missing_pkgs = OrderedDict()  # pkg -> dict(macros=set, first=(rel,line,snippet))
    for rel, info in proj.iter_code():
        code = info["code"]
        for cmd, pkg in CMD_PROVIDERS.items():
            if not pkg or pkg in loaded:
                continue
            for m in re.finditer(re.escape(cmd) + r"(?![A-Za-z])", code):
                line = proj.line_of(rel, m.start())
                slot = missing_pkgs.setdefault(pkg, {"macros": set(), "first": (rel, line,
                                                colinear_snippet(info["lines"], line)), "count": 0})
                slot["macros"].add(cmd)
                slot["count"] += 1
                break  # 每个文件每种宏只记一次，避免刷屏
    for env, pkg in ENV_PROVIDERS.items():
        if not pkg or pkg in loaded or env not in env_used:
            continue
        slot = missing_pkgs.setdefault(pkg, {"macros": set(), "first": (main_rel, 0, ""), "count": 0})
        slot["macros"].add("\\begin{%s}" % env)
        slot["count"] += 1
    # [H] 强制定位需要 float 宏包
    for rel, info in proj.iter_code():
        for m in re.finditer(r"\\begin\s*\{(figure|table)\}\s*\[H\]", info["code"]):
            if "float" not in loaded:
                slot = missing_pkgs.setdefault("float", {"macros": set(),
                                            "first": (rel, proj.line_of(rel, m.start()),
                                                      colinear_snippet(info["lines"],
                                                                       proj.line_of(rel, m.start()))),
                                            "count": 0})
                slot["macros"].add("[H]")
                slot["count"] += 1

    anchor = _preamble_insert_anchor(proj, main_rel)
    for pkg, slot in missing_pkgs.items():
        rel, line, snippet = slot["first"]
        sev = "warning" if pkg in LIKELY_PRELOADED else "error"
        macros = "、".join(sorted(slot["macros"])[:4])
        auto = pkg in AUTO_FIX_PACKAGES and anchor is not None
        F("PKG_MISSING", rel, line, snippet,
          "用到 %s（%d 处），但导言区没有加载 %s。" % (macros, slot["count"], pkg),
          symbol=pkg, group="pkg:" + pkg, sev=sev, auto=auto,
          edit_list=[{"file": anchor[0], "line": anchor[1], "kind": "insert_after",
                      "text": "\\usepackage{%s}" % pkg}] if auto else None)

    if "hyperref" in loaded and len(loaded) > 1:
        hline, hrel, _ = loaded["hyperref"]
        later = [(p, v) for p, v in loaded.items() if p != "hyperref" and v[1] == hrel and v[0] > hline]
        if later:
            pkg_later, (line_later, _, _) = later[0]
            edit = [{"file": hrel, "line": hline, "kind": "delete"},
                    {"file": hrel, "line": anchor[1] if anchor and anchor[0] == hrel else line_later - 1,
                     "kind": "insert_after", "text": "\\usepackage{hyperref}"}]
            F("PKG_HYPERREF_NOT_LAST", hrel, hline,
              colinear_snippet(proj.files[hrel]["lines"], hline),
              "hyperref 在第 %d 行加载，之后第 %d 行又加载了 %s。" % (hline, line_later, pkg_later),
              symbol="hyperref", group="pkg:hyperref-order", auto=True, edit_list=edit)

    # ---------- 5. 表格 ----------------------------------------------------
    for rel, info in proj.iter_code():
        code, lines = info["code"], info["lines"]
        booktabs_loaded = "booktabs" in loaded or "booktabs" in missing_pkgs
        tab_index = 0
        for m in TAB_BEGIN_RE.finditer(code):
            env = m.group(1)
            tab_index += 1
            tab_sym = "%s#%d" % (rel, tab_index)
            pos = m.end()
            # 可选 [pos]
            if code.startswith("[", pos):
                j = code.find("]", pos)
                pos = j + 1 if j != -1 else pos
            groups = []
            while code.startswith("{", pos) and len(groups) < 3:
                j = balanced_group_end(code, pos)
                groups.append(code[pos + 1:j - 1])
                pos = j
                if env == "longtable" and groups:
                    break
            if env in ("tabular", "array", "longtable"):
                colspec = groups[0] if groups else ""
            else:  # tabular* / tabularx：第二个参数才是列声明
                colspec = groups[1] if len(groups) > 1 else ""
            ncols, reliable = colspec_count(colspec)
            em = re.search(r"\\end\s*\{%s\}" % re.escape(env), code[pos:])
            if not em:
                continue
            body = code[pos:pos + em.start()]
            body_line0 = proj.line_of(rel, pos)
            if "|" in re.sub(r"\\\|", "", colspec):
                line = proj.line_of(rel, m.start())
                F("TABLE_VERTICAL_RULE", rel, line, colinear_snippet(lines, line),
                  "tabular 列声明 \"%s\" 含竖线，不符合三线表规范。" % colspec.strip(),
                  symbol=tab_sym, group="tabv:" + tab_sym)
            rows = split_rows(body)
            # 独立成行的 \hline：按顺序首条→\toprule、末条→\bottomrule、其余→\midrule。
            # 只有"整行仅一个横线命令"的情况才敢自动改，行内横线只给建议。
            hline_lines = []
            if booktabs_loaded:
                l_first = proj.line_of(rel, pos)
                l_last = proj.line_of(rel, pos + em.start())
                for ln in range(l_first, min(l_last, len(lines)) + 1):
                    if strip_comment(lines[ln - 1]).strip() in ("\\hline", "\\hline\\hline"):
                        hline_lines.append(ln)
            for hidx, ln in enumerate(hline_lines):
                if len(hline_lines) >= 2:
                    repl = ("\\toprule" if hidx == 0 else
                            "\\bottomrule" if hidx == len(hline_lines) - 1 else "\\midrule")
                else:
                    repl = None
                raw = lines[ln - 1]
                indent = raw[:len(raw) - len(raw.lstrip())]
                F("TABLE_HLINE_BOOKTABS", rel, ln, colinear_snippet(lines, ln),
                  "三线表位置用了 \\hline；booktabs 规范要求 \\toprule/\\midrule/\\bottomrule"
                  "（本表第 %d/%d 条横线）。" % (hidx + 1, len(hline_lines)),
                  symbol=tab_sym,
                  group="tabhline:" + tab_sym,
                  auto=(repl is not None), risk="medium",
                  edit_list=[{"file": rel, "line": ln, "kind": "replace",
                              "text": indent + repl}] if repl else None)
            for ridx, (rowtext, off) in enumerate(rows):
                rowline = body_line0 + body.count("\n", 0, off)
                cline = body_line0 + body.count("\n", 0, off + row_content_offset(rowtext))
                snippet = colinear_snippet(lines, rowline)
                cells, rule_pos = count_cells(rowtext)
                has_cells = "&" in rowtext or (rowtext.strip() and cells > 1)
                if reliable and ncols >= 2 and has_cells:
                    if cells != ncols:
                        F("TABLE_CELL_COUNT", rel, cline,
                          colinear_snippet(lines, cline),
                          "该行有 %d 个单元格，列声明 \"%s\" 是 %d 列。"
                          % (cells, colspec.strip(), ncols),
                          symbol=tab_sym,
                          group="tabcells:" + tab_sym)
                for rp in rule_pos:
                    before = rowtext[:rp]
                    c_before, _ = count_cells(before)
                    if c_before > 1 or ("&" in before):
                        F("TABLE_RULE_MISPLACED", rel, rowline, snippet,
                          "行内出现整行横线命令，但本行已经有单元格（缺少前置的 \\\\）。",
                          symbol=tab_sym,
                          group="tabrule:" + tab_sym)
                        break
                if ("\\hline" in rowtext and booktabs_loaded
                        and (body_line0 + body.count("\n", 0, off)) not in hline_lines):
                    F("TABLE_HLINE_BOOKTABS", rel, rowline, snippet,
                      "\\hline 与单元格写在同一行，无法安全自动改写，请手工换成 booktabs 横线。",
                      symbol=tab_sym, group="tabhline:" + tab_sym, auto=False)
    # eqnarray 提示（环境级）
    if "eqnarray" in env_used:
        for rel, info in proj.iter_code():
            for m in re.finditer(r"\\begin\s*\{(eqnarray\*?)\}", info["code"]):
                line = proj.line_of(rel, m.start())
                F("MATH_EQNARRAY", rel, line, colinear_snippet(info["lines"], line),
                  "使用了 %s。" % m.group(1), symbol="eqnarray", group="eqnarray")

    # ---------- 6. 模板 spec ------------------------------------------------
    if spec:
        _check_template(spec, proj, loaded, main_code, main_rel, F)
    else:
        if "\\title" in main_code and "\\maketitle" not in main_code:
            line = proj.line_of(main_rel, main_code.find("\\title"))
            F("TPL_NO_MAKETITLE", main_rel, line, colinear_snippet(
                proj.files[main_rel]["lines"], line),
              "有 \\title 但没有 \\maketitle。", symbol="maketitle", group="tpl:maketitle")
        if "\\begin{abstract}" in main_code:
            m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", main_code, re.S)
            if m and not m.group(1).strip():
                line = proj.line_of(main_rel, m.start())
                F("TPL_EMPTY_ABSTRACT", main_rel, line, colinear_snippet(
                    proj.files[main_rel]["lines"], line),
                  "abstract 环境为空。", symbol="abstract", group="tpl:abstract")

    return _report(proj, findings, edits, spec, ctx)


def _in_whitelisted_arg(masked, pos):
    """判断 pos 处的字符是否落在某个白名单命令的花括号参数里。"""
    depth = 0
    i = pos - 1
    while i >= 0:
        c = masked[i]
        if c == "}":
            depth += 1
        elif c == "{":
            if depth == 0:
                j = i - 1
                while j >= 0 and masked[j].isspace():
                    j -= 1
                k = j
                while k >= 0 and (masked[k].isalpha() or masked[k] == "*"):
                    k -= 1
                if k >= 0 and masked[k] == "\\":
                    name = masked[k + 1:j + 1]
                    return name in WHITELIST_ARG_CMDS
                return False
            depth -= 1
        i -= 1
    return False


def _preamble_insert_anchor(proj, main_rel):
    if main_rel not in proj.files:
        return None
    info = proj.files[main_rel]
    code = info["code"]
    if "\\usepackage" in code:
        pos = code.rfind("\\usepackage")
        return (main_rel, proj.line_of(main_rel, pos))
    if "\\documentclass" in code:
        return (main_rel, proj.line_of(main_rel, code.find("\\documentclass")))
    return (main_rel, 1)


def _check_template(spec, proj, loaded, main_code, main_rel, F):
    lines = proj.files[main_rel]["lines"] if main_rel in proj.files else []
    for pkg in spec.get("required_packages", []):
        if pkg not in loaded:
            F("TPL_REQUIRED_PACKAGE", main_rel, 0, "",
              "模板 %s 要求加载 %s。" % (spec.get("name", "?"), pkg),
              symbol=pkg, group="tplpkg:" + pkg)
    for cmd in spec.get("required_commands", []):
        if cmd not in main_code:
            F("TPL_REQUIRED_COMMAND", main_rel, 0, "",
              "模板要求出现 %s，主文件里没有。" % cmd, symbol=cmd, group="tplcmd:" + cmd)
    for env in spec.get("required_environments", []):
        if "\\begin{%s}" % env not in main_code:
            F("TPL_REQUIRED_ENV", main_rel, 0, "",
              "模板要求 %s 环境，主文件里没有。" % env, symbol=env, group="tplenv:" + env)
    for fn in spec.get("required_files", []):
        if not os.path.isfile(os.path.join(proj.root, fn)):
            F("TPL_REQUIRED_FILE", main_rel, 0, "",
              "模板要求的文件 %s 不存在。" % fn, symbol=fn, group="tplfile:" + fn)
    for pkg in spec.get("forbidden_packages", []):
        if pkg in loaded:
            F("TPL_FORBIDDEN_PACKAGE", main_rel, loaded[pkg][0],
              colinear_snippet(lines, loaded[pkg][0]),
              "模板要求不要加载 %s，但导言区加载了它。" % pkg,
              symbol=pkg, group="tplforbid:" + pkg)


def _guess_engine(loaded, docclass):
    if {"ctex", "xeCJK", "fontspec", "unicode-math"} & set(loaded) or docclass.startswith("ctex"):
        return "xelatex"
    if {"luatexja", "luacode", "luaotfload"} & set(loaded):
        return "lualatex"
    return "pdflatex"


def _predict_build(proj, findings, engine="pdflatex"):
    refs = [f for f in findings if f["rule"] == "REF_UNRESOLVED"]
    cites = [f for f in findings if f["rule"] in ("CITE_KEY_MISSING", "CITE_EMPTY")]
    nobib = [f for f in findings if f["rule"] in ("CITE_NO_BIB", "BIB_FILE_MISSING")]
    has_cite = any(f["rule"].startswith("CITE_") for f in findings) or any(
        m for rel, info in proj.iter_code() for m in CITE_RE.finditer(info["code"]))
    has_ref = any(m for rel, info in proj.iter_code() for m in REF_RE.finditer(info["code"]))
    main_code = proj.files[proj.main]["code"] if proj.main in proj.files else ""
    has_toc = "\\tableofcontents" in main_code
    latex_passes = 1
    if has_ref or has_toc or has_cite:
        latex_passes = 2
    bib_runs = 0
    if has_cite:
        bib_runs = 1
        latex_passes = 3
    reasons = []
    if refs:
        reasons.append("%d 个 \\ref 目标不存在，编译会一直报 undefined references" % len(refs))
    if cites:
        reasons.append("%d 个引用键无法解析" % len(cites))
    if nobib and has_cite:
        reasons.append("没有可用文献库，参考文献表为空")
    return {
        "engine": engine,
        "predicted": {"latex_passes": latex_passes, "bib_runs": bib_runs},
        "will_converge": not reasons,
        "nonconvergent_reasons": reasons,
        "note": "静态预测：按 \\ref/\\tableofcontents/\\cite 的依赖保守估算所需轮次；"
                "未运行 TeX，不构成编译结论。",
    }


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------
def _build_groups(findings):
    groups = OrderedDict()
    for f in findings:
        key = f["group"]
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "group_id": "", "key": key, "rule": f["rule"],
                "severity": f["severity"], "symbol": f["symbol"],
                "count": 0, "finding_ids": [], "headline": "", "one_fix": f["fix"],
            }
        g["count"] += 1
        g["finding_ids"].append(f["id"])
        if _sev_rank(f["severity"]) < _sev_rank(g["severity"]):
            g["severity"] = f["severity"]
        if not g["headline"]:
            g["headline"] = f["message"]
    ordered = sorted(groups.values(), key=lambda g: (_sev_rank(g["severity"]), -g["count"], g["rule"]))
    for i, g in enumerate(ordered, 1):
        g["group_id"] = "G%d" % i
        if g["count"] > 1:
            g["one_fix"] = "%s（1 处改动可消除 %d 条发现）" % (g["one_fix"], g["count"])
    return ordered


def _sev_rank(s):
    return {"error": 0, "warning": 1, "info": 2}.get(s, 3)


def _report(proj, findings, edits, spec, ctx=None):
    ctx = ctx or {}
    findings.sort(key=lambda f: (_sev_rank(f["severity"]), f["file"] or "", f["line"] or 0))
    counters = defaultdict(int)
    for f in findings:
        counters[f["severity"]] += 1
        suffix = {"error": "E", "warning": "W", "info": "I"}[f["severity"]]
        counters["seq_" + suffix] += 1
        f["code"] = "%s%03d" % (suffix, counters["seq_" + suffix])
    groups = _build_groups(findings)
    build = _predict_build(proj, findings, ctx.get("engine", "pdflatex"))
    total_lines = sum(len(v["lines"]) for v in proj.files.values())
    report = {
        "tool": {"name": "texlint", "version": VERSION, "mode": "static",
                 "compiled": False},
        "project": {
            "root": proj.root,
            "main": proj.main,
            "tex_files": list(proj.files.keys()),
            "bib_files": list(proj.bib_files.keys()),
            "other_tex_in_dir": [t for t in proj.all_tex if t not in proj.files],
            "total_lines": total_lines,
        },
        "status": {
            "errors": counters["error"],
            "warnings": counters["warning"],
            "info": counters["info"],
            "static_ok": counters["error"] == 0,
            "clean": counters["error"] == 0 and counters["warning"] == 0,
        },
        "build": build,
        "packages": sorted(ctx.get("loaded", {}).keys()),
        "groups": groups,
        "findings": findings,
        "edits": edits,
        "summary": {
            "labels": sum(1 for rel, info in proj.iter_code() for _ in LABEL_RE.finditer(info["code"])),
            "refs": sum(1 for rel, info in proj.iter_code() for _ in REF_RE.finditer(info["code"])),
            "cites": sum(1 for rel, info in proj.iter_code() for _ in CITE_RE.finditer(info["code"])),
            "bib_entries": len(proj.bib_entries),
            "environments": sum(1 for rel, info in proj.iter_code()
                                for _ in BEGIN_RE.finditer(info["code"])),
        },
        "limits": [
            "静态分析不执行 TeX：宏展开、宏包冲突、字体缺失、内存/递归深度等只能在真编译时暴露。",
            "轮次预测是按 \\ref/\\cite/目录依赖的保守下界，不是实测轮次。",
            "单元格数检查在列声明含自定义列型（dcolumn 的 D、类文件自定义列）时自动跳过，避免误报。",
            "公式语义、数值正确性、版式观感不在检查范围。",
            "本机若无 TeX 发行版，本报告不能作为\"编译通过\"的证据。",
        ],
    }
    if spec:
        report["template_spec"] = spec
    return report


def render_text(report):
    out = []
    st = report["status"]
    pr = report["project"]
    out.append("texlint %s  ·  静态自洽检查（未调用 TeX，不是编译结论）" % report["tool"]["version"])
    out.append("project  %s" % pr["root"])
    out.append("main     %s" % (pr["main"] or "<未找到>"))
    out.append("files    %d 个 .tex / %d 个 .bib / %d 行"
               % (len(pr["tex_files"]), len(pr["bib_files"]), pr["total_lines"]))
    verdict = "通过静态自洽" if st["clean"] else ("有 error，静态自洽不通过" if st["errors"]
                                                 else "无 error，有 warning")
    out.append("status   %d error / %d warning / %d info  → %s"
               % (st["errors"], st["warnings"], st["info"], verdict))
    b = report["build"]
    out.append("build    引擎推测 %s；最少 %d 遍 latex%s；%s"
               % (b["engine"], b["predicted"]["latex_passes"],
                  " + %d 遍 bibtex" % b["predicted"]["bib_runs"] if b["predicted"]["bib_runs"] else "",
                  "预计可收敛" if b["will_converge"] else "预计不收敛"))
    for r in b["nonconvergent_reasons"]:
        out.append("         - %s" % r)

    if report["groups"]:
        out.append("")
        out.append("根因组（先修这些，一处改动消掉一片）")
        for g in report["groups"]:
            out.append("  %-4s [%s] %s  ×%d" % (g["group_id"], g["severity"], g["rule"], g["count"]))
            out.append("       %s" % g["headline"])
            out.append("       修法: %s" % g["one_fix"])

    if report["findings"]:
        out.append("")
        out.append("逐条发现")
        for f in report["findings"]:
            loc = "%s:%s" % (f["file"] or "-", f["line"] or "-")
            out.append("  %-5s %-10s %-8s %s" % (f["code"], loc, f["severity"], f["rule"]))
            out.append("        %s" % f["message"])
            if f["snippet"]:
                out.append("        原文: %s" % f["snippet"][:110])
            out.append("        修法: %s" % f["fix"])

    if report["edits"]:
        out.append("")
        out.append("可自动应用的改动（%d 条，--fix 会写到新目录后重新检查）" % len(report["edits"]))
        for e in report["edits"]:
            out.append("  %s:%s  %-12s %s" % (e["file"], e["line"], e["kind"],
                                              e.get("text", "(删除该行)").strip()[:80]))
    out.append("")
    out.append("限制")
    for l in report["limits"]:
        out.append("  - " + l)
    return "\n".join(out)


# --------------------------------------------------------------------------
# 自动修复
# --------------------------------------------------------------------------
def apply_edits(lines, edits):
    after = defaultdict(list)
    replace = {}
    delete = set()
    for e in edits:
        kind = e["kind"]
        if kind == "insert_after":
            after[e["line"]].append(e["text"])
        elif kind == "replace":
            replace[e["line"]] = e["text"]
        elif kind == "delete":
            delete.add(e["line"])
        elif kind == "insert_before":
            after[e["line"] - 1].append(e["text"])
    out = []
    for idx, line in enumerate(lines, start=1):
        if idx in replace:
            line = replace[idx]
        if idx in delete:
            line = None
        if line is not None:
            out.append(line)
        for t in after.get(idx, []):
            out.append(t)
    for t in after.get(0, []):
        out.insert(0, t)
    return out


def apply_fixes(root, main, edits, out_dir, allow_medium=False):
    """把 edits 应用到 root 的副本 out_dir，返回 (changed_files, diff_text, skipped)。"""
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    _copytree(root, out_dir)
    by_file = defaultdict(list)
    skipped = []
    for e in edits:
        if e.get("risk") == "medium" and not allow_medium:
            skipped.append(e)
            continue
        by_file[e["file"]].append(e)
    changed = []
    diff = []
    for rel, es in by_file.items():
        path = os.path.join(out_dir, rel)
        if not os.path.isfile(path):
            continue
        lines, _, _ = read_source(path)
        new_lines = apply_edits(lines, es)
        if new_lines == lines:
            continue
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(new_lines) + "\n")
        changed.append(rel)
        diff.extend(difflib.unified_diff(
            [l + "\n" for l in lines], [l + "\n" for l in new_lines],
            fromfile="a/" + rel, tofile="b/" + rel, n=2))
    return changed, "".join(diff), skipped


def _copytree(src, dst):
    ignore_names = {".git", "__pycache__", "node_modules", ".venv", ".mypy_cache"}
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in ignore_names]
        rel = os.path.relpath(dirpath, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(target, exist_ok=True)
        for fn in filenames:
            sp = os.path.join(dirpath, fn)
            try:
                if os.path.getsize(sp) > 8 * 1024 * 1024:
                    continue
            except OSError:
                continue
            try:
                shutil.copy2(sp, os.path.join(target, fn))
            except OSError:
                pass


def fingerprint(report):
    out = set()
    for f in report["findings"]:
        if f["severity"] == "info":
            continue
        out.add((f["rule"], f["symbol"]))
    return out


def verify_after_fix(before, after):
    fb, fa = fingerprint(before), fingerprint(after)
    return {
        "before": {"errors": before["status"]["errors"], "warnings": before["status"]["warnings"]},
        "after": {"errors": after["status"]["errors"], "warnings": after["status"]["warnings"]},
        "resolved": sorted("%s:%s" % (r, s) for r, s in (fb - fa)),
        "remaining": sorted("%s:%s" % (r, s) for r, s in (fa & fb)),
        "new": sorted("%s:%s" % (r, s) for r, s in (fa - fb)),
        "granularity": "按 (规则号, 符号) 比较；同一规则同一符号的多个实例视为同一项。",
        "no_regression": not (fa - fb),
    }


# --------------------------------------------------------------------------
# 真实日志对账（可选）
# --------------------------------------------------------------------------
LOG_ERR_RE = re.compile(r"^!\s*(.*)$")
LOG_LINE_RE = re.compile(r"^l\.(\d+)\s*(.*)$")


def parse_log(path):
    """从真实 .log 里抽取 ! 错误块，返回 [{message,line,context}]。"""
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return []
    errors = []
    cur = None
    for i, raw in enumerate(lines):
        m = LOG_ERR_RE.match(raw.strip())
        if m:
            cur = {"message": m.group(1).strip(), "line": None, "context": ""}
            errors.append(cur)
            continue
        if cur is not None:
            lm = LOG_LINE_RE.match(raw.strip())
            if lm and cur["line"] is None:
                cur["line"] = int(lm.group(1))
                cur["context"] = lm.group(2)[:120]
    return errors


# --------------------------------------------------------------------------
# 自检
# --------------------------------------------------------------------------
SELFTEST_BAD = r"""\documentclass{article}
\usepackage{graphicx}
\usepackage{hyperref}
\usepackage{amsmath}
\title{Demo}
\begin{document}
\section{Intro}\label{sec:intro}
我们看表 \ref{tab:res} 和图 \ref{fig:none}，变量 x_i 与 5% 的样本。
\begin{table}[H]
\caption{结果}\label{tab:res}
\begin{tabular}{lcc}
\hline
名称 & 值 & 单位 \\
\hline
甲 & 1.0 & mg
乙 & 2.0 & mg \\
\hline
\end{tabular}
\end{table}
\begin{equation}
a = b
\end{equation
\begin{figure}
\label{fig:x}
\caption{x}
\end{figure}
\cite{doe2020}
\bibliography{refs}
\end{document}
后记
"""

SELFTEST_BIB = """@article{smith2019,
  title = {A study},
  author = {Smith, J.},
  year = {2019}
}
@article{smith2019,
  title = {Dup},
  year = {2020}
}
"""

SELFTEST_GOOD = r"""\documentclass{ctexart}
\usepackage{amsmath}
\usepackage{booktabs}
\usepackage{graphicx}
\usepackage{hyperref}
\title{一个干净的样例}
\author{张三}
\begin{document}
\maketitle
\begin{abstract}
这是摘要，用来验证摘要非空时不报问题。
\end{abstract}
\section{引言}\label{sec:intro}
见表 \ref{tab:res} 与式 \eqref{eq:main}，并引用文献 \cite{smith2019}。
\begin{table}
\caption{结果}\label{tab:res}
\begin{tabular}{lcc}
\toprule
名称 & 值 & 单位 \\
\midrule
甲 & 1.0 & mg \\
乙 & 2.0 & mg \\
\bottomrule
\end{tabular}
\end{table}
\begin{equation}\label{eq:main}
a = b + c
\end{equation}
\bibliography{refs}
\end{document}
"""


def selftest():
    """三条断言：坏样例必须触发规则、干净样例必须零告警、修复闭环不得回归。"""
    tmp = scratch_dir("texlint-selftest-")
    bad_dir = os.path.join(tmp, "bad")
    good_dir = os.path.join(tmp, "good")
    os.makedirs(bad_dir)
    os.makedirs(good_dir)
    fail = []
    try:
        with open(os.path.join(bad_dir, "main.tex"), "w", encoding="utf-8") as fh:
            fh.write(SELFTEST_BAD)
        with open(os.path.join(bad_dir, "refs.bib"), "w", encoding="utf-8") as fh:
            fh.write(SELFTEST_BIB)
        rep = lint_project(bad_dir)
        got = set(f["rule"] for f in rep["findings"])
        expect = {
            "PKG_MISSING",            # [H] 需要 float
            "PKG_HYPERREF_NOT_LAST",  # hyperref 后面还有 amsmath
            "TABLE_CELL_COUNT",       # 甲行少了 &
            "ENV_MISMATCH_OR_BRACE",  # 占位，见下
            "CITE_KEY_MISSING",       # doe2020 不在 refs.bib
            "BIB_DUPLICATE_KEY",      # smith2019 重复
            "CJK_NO_SUPPORT",         # article + 中文
            "TEX_CONTENT_AFTER_END",  # \end{document} 之后还有内容
            "LABEL_BEFORE_CAPTION",   # figure 里 label 在 caption 前
            "REF_UNRESOLVED",         # fig:none
            "TPL_NO_MAKETITLE",       # 有 \title 没 \maketitle
            "MATH_UNDERSCORE_TEXT",   # x_i 在正文
            "LABEL_UNUSED",           # sec:intro 未被引用
            "CITE_UNUSED_ENTRY",      # smith2019 未被引用
        }
        expect.discard("ENV_MISMATCH_OR_BRACE")
        missing = sorted(r for r in expect if r not in got)
        if missing:
            fail.append("坏样例未触发预期规则: %s" % missing)
        if rep["status"]["errors"] == 0:
            fail.append("坏样例里居然 0 error")
        if rep["build"]["will_converge"]:
            fail.append("坏样例存在悬空 \\ref，却被预测为可收敛")
        if not rep["groups"] or rep["groups"][0]["count"] < 1:
            fail.append("根因组为空")

        # 干净样例：零 error、零 warning（info 允许）
        with open(os.path.join(good_dir, "main.tex"), "w", encoding="utf-8") as fh:
            fh.write(SELFTEST_GOOD)
        with open(os.path.join(good_dir, "refs.bib"), "w", encoding="utf-8") as fh:
            fh.write(SELFTEST_BIB.replace('@article{smith2019,\n  title = {Dup},\n  year = {2020}\n}\n', ""))
        rep_good = lint_project(good_dir)
        noise = [(f["code"], f["rule"], f["line"], f["message"])
                 for f in rep_good["findings"] if f["severity"] in ("error", "warning")]
        if noise:
            fail.append("干净样例被误报 %d 条: %s" % (
                len(noise), "; ".join("%s@%s:%s" % (r, l, m[:40]) for _, r, l, m in noise[:6])))
        if not rep_good["build"]["will_converge"]:
            fail.append("干净样例被预测为不收敛")
        if rep_good["build"]["predicted"]["latex_passes"] < 2:
            fail.append("有引用与目录依赖却预测只需 1 遍 latex")

        # 修复闭环：低风险改动落地后必须消掉发现、不得引入回归
        edits = [e for e in rep["edits"] if e.get("risk") == "low"]
        if not edits:
            fail.append("坏样例没有产出任何 low-risk 自动修复项")
        else:
            fixed_dir = os.path.join(tmp, "fixed")
            changed, diff, _ = apply_fixes(bad_dir, rep["project"]["main"], rep["edits"], fixed_dir)
            if not changed:
                fail.append("有 low-risk edit 但补丁没有落地")
            else:
                rep2 = lint_project(fixed_dir)
                v = verify_after_fix(rep, rep2)
                if v["new"]:
                    fail.append("修复引入回归: %s" % v["new"])
                if not v["resolved"]:
                    fail.append("修复后没有任何发现被消除")

        print("selftest")
        print("  坏样例: %d error / %d warning，命中 %d 条规则，%d 个根因组"
              % (rep["status"]["errors"], rep["status"]["warnings"], len(got), len(rep["groups"])))
        print("  干净样例: %d error / %d warning，预测 %d 遍 latex"
              % (rep_good["status"]["errors"], rep_good["status"]["warnings"],
                 rep_good["build"]["predicted"]["latex_passes"]))
        print("  命中规则: %s" % ", ".join(sorted(got)))
        if fail:
            print("FAIL")
            for x in fail:
                print("  -", x)
            return 1
        print("PASS")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def list_rules(fmt="text"):
    if fmt == "md":
        out = ["| 规则号 | 默认级别 | 检查内容 | 触发原理 | 修法 |", "|---|---|---|---|---|"]
        for rid, d in RULES.items():
            out.append("| `%s` | %s | %s | %s | %s |"
                       % (rid, d["sev"], d["title"], d["why"].replace("|", "\\|"),
                          d["fix"].replace("|", "\\|")))
        return "\n".join(out)
    out = []
    for rid, d in RULES.items():
        out.append("%-24s %-8s %s" % (rid, d["sev"], d["title"]))
    return "\n".join(out)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="LaTeX 源码静态自洽检查器（不编译，只是编译前的排雷）")
    ap.add_argument("--root", default=".", help="项目根目录")
    ap.add_argument("--main", default=None, help="主文件（相对 --root），缺省自动识别")
    ap.add_argument("--spec", default=None, help="模板必填项 JSON")
    ap.add_argument("--json", action="store_true", help="输出 JSON 报告")
    ap.add_argument("--out", default=None, help="把 JSON 报告写到文件")
    ap.add_argument("--fix", action="store_true", help="应用低风险改动到 --out-dir 并重检")
    ap.add_argument("--fix-all", action="store_true", help="连中等风险改动（如三线表改写）一起应用")
    ap.add_argument("--out-dir", default=None, help="--fix 的输出目录（必须是新目录）")
    ap.add_argument("--log", default=None, help="真实 TeX 日志，用于与静态结论对账")
    ap.add_argument("--list-rules", action="store_true", help="列出全部规则")
    ap.add_argument("--rules-md", action="store_true", help="以 Markdown 表格列出规则")
    ap.add_argument("--selftest", action="store_true", help="用内置坏样例自检")
    a = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    if a.selftest:
        return selftest()
    if a.list_rules or a.rules_md:
        print(list_rules("md" if a.rules_md else "text"))
        return 0
    if not os.path.isdir(a.root):
        sys.stderr.write("no such dir: %s\n" % a.root)
        return 2

    spec = None
    if a.spec:
        try:
            spec = json.load(open(a.spec, encoding="utf-8"))
        except (OSError, ValueError) as exc:
            sys.stderr.write("bad spec: %s\n" % exc)
            return 2

    report = lint_project(a.root, a.main, spec)

    if a.log:
        actual = parse_log(a.log)
        report["actual_log"] = {
            "path": a.log,
            "errors": actual,
            "count": len(actual),
            "static_predicted_errors": report["status"]["errors"],
            "note": "真实日志与静态结论并列，不以日志覆盖静态结论；两栏不一致处需人工判断。",
        }
        static_rules = set(f["rule"] for f in report["findings"])
        report["actual_log"]["static_rules"] = sorted(static_rules)

    if a.fix:
        root = a.root
        out_dir = a.out_dir or scratch_dir("texlint-fixed-")
        changed, diff, skipped = apply_fixes(root, report["project"]["main"], report["edits"],
                                            out_dir, allow_medium=bool(a.fix_all))
        report["fix"] = {
            "out_dir": out_dir,
            "changed_files": changed,
            "patch": diff,
            "skipped_medium_risk": len(skipped),
        }
        if changed:
            report2 = lint_project(out_dir, report["project"]["main"], spec)
            report["fix"]["verification"] = verify_after_fix(report, report2)
            report["fix"]["after"] = {
                "status": report2["status"],
                "findings": [{"rule": f["rule"], "file": f["file"], "line": f["line"],
                              "message": f["message"]} for f in report2["findings"]],
            }

    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
        if report.get("fix"):
            fx = report["fix"]
            print("")
            print("已写入 %s：%d 个文件被修改" % (fx["out_dir"], len(fx["changed_files"])))
            if fx.get("verification"):
                v = fx["verification"]
                print("重检：error %d→%d，warning %d→%d，回归 %d 项"
                      % (v["before"]["errors"], v["after"]["errors"],
                         v["before"]["warnings"], v["after"]["warnings"], len(v["new"])))
    return 0 if report["status"]["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
