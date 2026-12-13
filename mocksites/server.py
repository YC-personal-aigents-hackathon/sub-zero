"""Mock gym site (owner: sumanthvelagala). Run: python -m mocksites.server"""
from fastapi import FastAPI

app = FastAPI()


@app.get("/")
def home():
    return {"site": "IronGym mock"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, port=8001)
