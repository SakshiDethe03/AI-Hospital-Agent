from fastapi import FastAPI

app = FastAPI(
    title="AI Hospital Appintment Agent",
    description="Agentic AI Hospital Management System",
    version="1.0.0"
)

@app.get("/")
def home():
    return {
        "message": "AI Hospital Agent API is running"
    }
    
@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }    