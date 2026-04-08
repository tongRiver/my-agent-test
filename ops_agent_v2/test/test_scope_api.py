#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time    : 2026/4/8 21:17
# @Author  : pym
# @File    : test_scope_api.py
# @Project : zm-agent-session-test
# @Desc    : 此处填写文件描述

from openai import OpenAI

client = OpenAI(
    base_url='https://api-inference.modelscope.cn/v1',
    api_key='ms-d5c58678-84c1-4276-819a-cbb7a156cd98', # ModelScope Token
)

response = client.chat.completions.create(
    model='ZhipuAI/GLM-5', # ModelScope Model-Id, required
    messages=[
        {
            'role': 'user',
            'content': '你好'
        }
    ],
    stream=False
)

print(response.choices[0].message.reasoning_content)
print('\n\n === Final Answer ===\n')
print(response.choices[0].message.content)
