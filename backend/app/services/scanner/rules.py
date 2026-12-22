"""Detection tables. A technology is only reported when a file or a declared dependency proves it."""

# Directories with third-party or generated code: excluded from every statistic.
IGNORED_DIRS = {
    "node_modules", "vendor", "vendors", "third_party", "bower_components", "dist", "build", "target", "out",
    ".next", ".nuxt", ".venv", "venv", "env", "__pycache__", ".git", ".idea", ".gradle", "coverage", "Pods",
}

LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "SCSS", ".sass": "Sass", ".less": "Less", ".vue": "Vue", ".svelte": "Svelte",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".cs": "C#", ".c": "C", ".h": "C", ".cpp": "C++",
    ".cc": "C++", ".hpp": "C++", ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP", ".swift": "Swift",
    ".dart": "Dart", ".sh": "Shell", ".bash": "Shell", ".ps1": "PowerShell", ".sql": "SQL", ".r": "R",
    ".lua": "Lua", ".ex": "Elixir", ".exs": "Elixir", ".scala": "Scala", ".tf": "HCL",
}

# (ecosystem, dependency) -> (name, kind)
FRAMEWORKS = {
    "python": {
        "fastapi": ("FastAPI", "backend"), "django": ("Django", "backend"), "flask": ("Flask", "backend"),
        "starlette": ("Starlette", "backend"), "aiohttp": ("aiohttp", "backend"),
        "sqlalchemy": ("SQLAlchemy", "database"), "alembic": ("Alembic", "database"),
        "pydantic": ("Pydantic", "library"), "celery": ("Celery", "backend"),
        "streamlit": ("Streamlit", "frontend"), "anthropic": ("Anthropic SDK", "ai"), "openai": ("OpenAI SDK", "ai"),
        "ollama": ("Ollama SDK", "ai"), "langchain": ("LangChain", "ai"), "torch": ("PyTorch", "ai"),
        "tensorflow": ("TensorFlow", "ai"), "scikit-learn": ("scikit-learn", "ai"), "pandas": ("pandas", "library"),
        "numpy": ("NumPy", "library"), "scrapy": ("Scrapy", "library"), "mcp": ("MCP SDK", "ai"),
    },
    "npm": {
        "react": ("React", "frontend"), "vue": ("Vue", "frontend"), "@angular/core": ("Angular", "frontend"),
        "svelte": ("Svelte", "frontend"), "next": ("Next.js", "frontend"), "nuxt": ("Nuxt", "frontend"),
        "astro": ("Astro", "frontend"), "tailwindcss": ("Tailwind CSS", "frontend"), "vite": ("Vite", "build"),
        "webpack": ("webpack", "build"), "express": ("Express", "backend"), "@nestjs/core": ("NestJS", "backend"),
        "fastify": ("Fastify", "backend"), "hono": ("Hono", "backend"), "electron": ("Electron", "desktop"),
        "react-native": ("React Native", "mobile"), "@ionic/core": ("Ionic", "mobile"),
        "prisma": ("Prisma", "database"), "@prisma/client": ("Prisma", "database"),
        "drizzle-orm": ("Drizzle", "database"), "mongoose": ("Mongoose", "database"),
        "chart.js": ("Chart.js", "library"), "three": ("three.js", "library"),
        "@anthropic-ai/sdk": ("Anthropic SDK", "ai"), "openai": ("OpenAI SDK", "ai"),
        "@modelcontextprotocol/sdk": ("MCP SDK", "ai"),
    },
    "composer": {"laravel/framework": ("Laravel", "backend"), "symfony/framework-bundle": ("Symfony", "backend")},
    "rubygems": {"rails": ("Ruby on Rails", "backend"), "sinatra": ("Sinatra", "backend")},
    "go": {
        "github.com/gin-gonic/gin": ("Gin", "backend"), "github.com/labstack/echo/v4": ("Echo", "backend"),
        "github.com/gofiber/fiber/v2": ("Fiber", "backend"),
    },
    "cargo": {
        "axum": ("Axum", "backend"), "actix-web": ("Actix Web", "backend"), "rocket": ("Rocket", "backend"),
        "tauri": ("Tauri", "desktop"), "tokio": ("Tokio", "library"),
    },
    "pub": {"flutter": ("Flutter", "mobile")},
}

TEST_FRAMEWORKS = {
    "python": {"pytest": "pytest", "hypothesis": "Hypothesis", "playwright": "Playwright", "selenium": "Selenium"},
    "npm": {"jest": "Jest", "vitest": "Vitest", "mocha": "Mocha", "cypress": "Cypress",
            "@playwright/test": "Playwright", "playwright": "Playwright", "@testing-library/react": "Testing Library"},
    "composer": {"phpunit/phpunit": "PHPUnit", "pestphp/pest": "Pest"},
    "rubygems": {"rspec": "RSpec", "rspec-rails": "RSpec"},
    "pub": {"flutter_test": "flutter_test"},
}

# File name -> test framework
TEST_CONFIG_FILES = {
    "pytest.ini": "pytest", "conftest.py": "pytest", "cypress.config.js": "Cypress", "cypress.config.ts": "Cypress",
    "jest.config.js": "Jest", "jest.config.ts": "Jest", "vitest.config.ts": "Vitest", "vitest.config.js": "Vitest",
    "playwright.config.ts": "Playwright", "playwright.config.js": "Playwright", "phpunit.xml": "PHPUnit",
}

# File name -> package manager
PACKAGE_MANAGERS = {
    "package-lock.json": "npm", "yarn.lock": "yarn", "pnpm-lock.yaml": "pnpm", "bun.lock": "bun", "bun.lockb": "bun",
    "poetry.lock": "poetry", "uv.lock": "uv", "Pipfile": "pipenv", "Pipfile.lock": "pipenv",
    "environment.yml": "conda", "pom.xml": "maven", "build.gradle": "gradle", "build.gradle.kts": "gradle",
    "composer.json": "composer", "Gemfile": "bundler", "go.mod": "go modules", "Cargo.toml": "cargo",
    "pubspec.yaml": "pub",
}
NODE_LOCKFILES = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb"}

COMPOSE_FILES = {"docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"}
