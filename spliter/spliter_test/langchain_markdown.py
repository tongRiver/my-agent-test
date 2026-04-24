#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/21 15:03
# @Author  : pym
# @File    : langchain_markdown.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from langchain_community.document_loaders import TextLoader

file_path = './sop.md'

# 1. 加载Markdown文件
loader = TextLoader(file_path, encoding="utf-8")
documents = loader.load()

# 合并所有加载的文档内容（适用于单文件场景）
doc_content = "\n".join([doc.page_content for doc in documents])

# 1. 定义你想要抓取的标题层级
headers_to_split_on = [
    ("#", "Header_1"),
    ("##", "Header_2"),
    ("###", "Header_3"),
]

# 2. 初始化标题切分器
markdown_splitter = MarkdownHeaderTextSplitter(
    headers_to_split_on=headers_to_split_on,
    strip_headers=False # 建议设为 False，让正文中保留标题文字，增强语义
)

# 假设 doc_content 是你的 SOP Markdown 内容
md_header_splits = markdown_splitter.split_text(doc_content)

# 3. 定义二级切分器（按字符长度）
# 对于运维文档，建议 chunk_size 在 500-800 字符之间
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=600,
    chunk_overlap=50, # 适当重叠防止语义断裂
    separators=["\n\n", "\n", "。", "！", "？", " ", ""]
)

# 执行最终切分
final_chunks = text_splitter.split_documents(md_header_splits)

cnt = 5
for chunk in final_chunks:
    if cnt == 0:
        break
    print(chunk)
    print('\n\n')
    cnt += 1

