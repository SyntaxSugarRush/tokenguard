from setuptools import setup, find_packages

setup(
    name="tokenguard",
    version="2.0.0",
    packages=find_packages(),
    install_requires=[
        "pyyaml>=6.0",
        "fastapi>=0.110",
        "uvicorn>=0.30",
        "httpx>=0.27",
    ],
    extras_require={
        "tiktoken": ["tiktoken>=0.7"],
    },
    entry_points={
        "console_scripts": [
            "tokenguard=tokenguard.cli:main",
        ],
    },
    python_requires=">=3.10",
)
