FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m nour && mkdir /data && chown nour /data
COPY eduvia.png *.py *.html classroom.js school.js lessons.js ./
COPY prompts ./prompts
ENV NOUR_DATA_DIR=/data
USER nour
EXPOSE 8000
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000"]
