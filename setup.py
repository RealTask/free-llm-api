#!/usr/bin/env python3
"""Setup script for Free LLM API."""

import os
from setuptools import setup, find_packages

this_directory = os.path.abspath(os.path.dirname(__file__))
with open(os.path.join(this_directory, "README.md"), encoding="utf-8") as f:
    long_description = f.read()

setup(
    name="free-llm-api",
    version="2.0.1",
    description="Unified async Python interface to free LLM, image, speech, and embedding providers",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Real Task",
    license="MIT",
    url="https://github.com/RealTask/free-llm-api",
    packages=find_packages(exclude=("tests", "tests.*", "examples", "examples.*")),
    python_requires=">=3.9",
    install_requires=[
        "httpx>=0.25.0",
        "pydantic>=2.5.0",
        "PyYAML>=6.0",
        "anyio>=4.0.0",
        "fastapi>=0.104.0",
        "uvicorn>=0.24.0",
        "Jinja2>=3.1.0",
    ],
    extras_require={
        "redis": ["redis>=5.0.0"],
        "local-inference": [
            "torch>=2.0.0",
            "transformers>=4.37.0",
            "accelerate>=0.25.0",
            "diffusers>=0.25.0",
        ],
        "dev": [
            "pytest>=7.4.0",
            "pytest-asyncio>=0.21.0",
            "pytest-mock>=3.12.0",
            "pytest-cov>=4.1.0",
            "mypy>=1.5.0",
            "ruff>=0.1.0",
            "black>=23.0.0",
            "isort>=5.12.0",
        ],
        "all": [
            "redis>=5.0.0",
            "torch>=2.0.0",
            "transformers>=4.37.0",
            "accelerate>=0.25.0",
            "diffusers>=0.25.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "llmapi=cli.main:main",
            "llmapi-server=free_llm_api.web.app:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Developers",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Software Development :: Libraries :: Python Modules",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
        "Framework :: FastAPI",
        "Framework :: AsyncIO",
        "Operating System :: OS Independent",
    ],
    keywords=[
        "llm", "ai", "api", "free", "providers", "groq", "openrouter",
        "huggingface", "mistral", "fastapi", "async", "streaming", "cli",
    ],
    project_urls={
        "Bug Reports": "https://github.com/RealTask/free-llm-api/issues",
        "Source": "https://github.com/RealTask/free-llm-api",
        "Documentation": "https://github.com/RealTask/free-llm-api#readme",
    },
)
