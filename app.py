
import os
import json
import pymysql
import redis

from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

# Redis connection
cache = redis.Redis(
    host=os.getenv("REDIS_HOST", "redis"),
    port=int(os.getenv("REDIS_PORT", 6379)),
    decode_responses=True
)

# MySQL connection
def get_db_connection():
    return pymysql.connect(
        host=os.getenv("DB_HOST", "mysql"),
        port=int(os.getenv("DB_PORT", 3306)),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME"),
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5
    )


# Home page
@app.route("/")
def home():
    return render_template("index.html")


# Application health check
@app.route("/health")
def health():
    return {
        "status": "healthy",
        "application": "ShopEasy"
    }


# MySQL health check
@app.route("/db-health")
def db_health():
    try:
        connection = get_db_connection()
        connection.close()
        return {"database": "connected"}
    except Exception:
        return {"database": "unavailable"}, 503


# Redis health check
@app.route("/redis-health")
def redis_health():
    try:
        cache.ping()
        return {"redis": "connected"}
    except Exception:
        return {"redis": "unavailable"}, 503


# Create a new order
@app.route("/orders", methods=["POST"])
def create_order():
    data = request.get_json()

    if not data or not all(
        key in data for key in ["customer_name", "product_name", "amount"]
    ):
        return {"error": "Missing required order fields"}, 400

    try:
        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:
                sql = """
                    INSERT INTO orders
                    (customer_name, product_name, amount)
                    VALUES (%s, %s, %s)
                """

                cursor.execute(sql, (
                    data["customer_name"],
                    data["product_name"],
                    data["amount"]
                ))

                order_id = cursor.lastrowid

            connection.commit()

        finally:
            connection.close()

        # Invalidate cached orders after successful insertion
        cache.delete("orders")

        return {
            "message": "Order created",
            "order_id": order_id
        }, 201

    except Exception:
        return {"error": "Unable to create order"}, 500


# Get all orders with Redis caching
@app.route("/orders", methods=["GET"])
def get_orders():
    try:
        # Step 1: Check Redis
        cached_orders = cache.get("orders")

        if cached_orders:
            print("Redis Cache HIT")
            return jsonify(json.loads(cached_orders))

        print("Redis Cache MISS")

        # Step 2: Fetch orders from MySQL
        connection = get_db_connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM orders ORDER BY id DESC"
                )
                orders = cursor.fetchall()

        finally:
            connection.close()

        # Step 3: Store orders in Redis for 60 seconds
        cache.setex(
            "orders",
            60,
            json.dumps(orders, default=str)
        )

        return jsonify(orders)

    except Exception:
        return {"error": "Unable to retrieve orders"}, 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)

