from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

# from app.config import AppConfig
from app.endpoints.router import router
from app.endpoints.web import router as web_router, STATIC_DIR


app = FastAPI(debug=True)

app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

# No luck with set up that properly
# app_config = AppConfig()
# app.add_middleware(
#     SessionMiddleware,
#     secret_key=app_config.session_secret_key,
#     max_age=app_config.session_max_age,
#     https_only=True,
#     same_site="none"
# )

app.include_router(router, prefix="/msx")

# TV web page (works in plain http TV browsers)
app.include_router(web_router)
app.mount("/tv/static", StaticFiles(directory=STATIC_DIR), name="tv_static")


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/tv/")
