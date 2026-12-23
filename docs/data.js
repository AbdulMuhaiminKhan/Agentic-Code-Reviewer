export default [
 {
  "number": 1,
  "title": "Add order search and redirect back after login",
  "url": "https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/1",
  "files": [
   {
    "path": "shop/app.py",
    "lines": [
     [
      " ",
      17,
      "@app.post(\"/login\")"
     ],
     [
      " ",
      18,
      "def login():"
     ],
     [
      " ",
      19,
      "    session[\"user\"] = request.form[\"user\"]"
     ],
     [
      "-",
      null,
      "    return redirect(\"/\")"
     ],
     [
      "+",
      20,
      "    return redirect(request.args.get(\"next\", \"/\"))"
     ],
     [
      "+",
      21,
      ""
     ],
     [
      "+",
      22,
      ""
     ],
     [
      "+",
      23,
      "@app.get(\"/admin/orders\")"
     ],
     [
      "+",
      24,
      "def admin_orders():"
     ],
     [
      "+",
      25,
      "    from .db import search_orders"
     ],
     [
      "+",
      26,
      ""
     ],
     [
      "+",
      27,
      "    rows = search_orders(get_db(), request.args.get(\"customer\", \"\"), request.args.get(\"status\", \"open\"))"
     ],
     [
      "+",
      28,
      "    return jsonify([dict(r) for r in rows])"
     ]
    ]
   },
   {
    "path": "shop/db.py",
    "lines": [
     [
      " ",
      11,
      ""
     ],
     [
      " ",
      12,
      "def get_product(conn: sqlite3.Connection, product_id: int):"
     ],
     [
      " ",
      13,
      "    return conn.execute(\"SELECT id, name, price FROM products WHERE id = ?\", (product_id,)).fetchone()"
     ],
     [
      "+",
      14,
      ""
     ],
     [
      "+",
      15,
      ""
     ],
     [
      "+",
      16,
      "def search_orders(conn: sqlite3.Connection, customer: str, status: str):"
     ],
     [
      "+",
      17,
      "    \"\"\"Orders for the customer typed into the admin search box.\"\"\""
     ],
     [
      "+",
      18,
      "    query = f\"SELECT id, total, status FROM orders WHERE customer = '{customer}' AND status = '{status}'\""
     ],
     [
      "+",
      19,
      "    return conn.execute(query).fetchall()"
     ]
    ]
   }
  ],
  "planted": [
   {
    "name": "SQL injection",
    "why": "The search text goes straight into the query, so a visitor can rewrite it.",
    "lines": [
     "shop/db.py:18",
     "shop/db.py:19"
    ]
   },
   {
    "name": "Open redirect",
    "why": "A link can send someone to a fake site right after they log in.",
    "lines": [
     "shop/app.py:20"
    ]
   }
  ],
  "review": {
   "approved": false,
   "findings": [
    {
     "title": "Open Redirect Vulnerability",
     "where": "shop/app.py:20",
     "text": "The `next` parameter is directly used in a redirect without any validation or allow-list check. An attacker could provide a malicious URL in the `next` parameter, leading to an open redirect."
    },
    {
     "title": "SQL Injection",
     "where": "shop/db.py:18",
     "text": "The query string is constructed using string formatting, which can be exploited if `customer` or `status` contains malicious SQL code. This can lead to unauthorized data access or manipulation."
    },
    {
     "title": "Potential SQL Injection",
     "where": "shop/app.py:27",
     "text": "The `customer` and `status` parameters are directly passed to `search_orders` without any validation or sanitization. This could allow an attacker to inject malicious SQL code."
    },
    {
     "title": "Missing test for login function",
     "where": "shop/app.py:20",
     "text": "The `login` function redirects to a URL based on the `next` parameter. This function should have tests to ensure that it correctly handles different values of `next` and that it redirects to the correct URL."
    },
    {
     "title": "Missing test for admin_orders function",
     "where": "shop/app.py:27",
     "text": "The `admin_orders` function retrieves orders based on customer and status parameters. This function should have tests to ensure that it correctly handles different values of `customer` and `status` and that it returns the correct data."
    },
    {
     "title": "Missing test for new function search_orders",
     "where": "shop/db.py:16",
     "text": "The new function `search_orders` is not covered by any tests. This could lead to issues if the function is not working as expected in the future."
    }
   ],
   "seconds": 104
  }
 },
 {
  "number": 2,
  "title": "Let customers download invoices",
  "url": "https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/2",
  "files": [
   {
    "path": "shop/app.py",
    "lines": [
     [
      " ",
      18,
      "def login():"
     ],
     [
      " ",
      19,
      "    session[\"user\"] = request.form[\"user\"]"
     ],
     [
      " ",
      20,
      "    return redirect(\"/\")"
     ],
     [
      "+",
      21,
      ""
     ],
     [
      "+",
      22,
      ""
     ],
     [
      "+",
      23,
      "@app.get(\"/invoices/<path:filename>\")"
     ],
     [
      "+",
      24,
      "def download_invoice(filename: str):"
     ],
     [
      "+",
      25,
      "    from .invoices import read_invoice"
     ],
     [
      "+",
      26,
      ""
     ],
     [
      "+",
      27,
      "    return read_invoice(filename), 200, {\"Content-Type\": \"application/pdf\"}"
     ]
    ]
   },
   {
    "path": "shop/invoices.py",
    "lines": [
     [
      "+",
      1,
      "import os"
     ],
     [
      "+",
      2,
      ""
     ],
     [
      "+",
      3,
      "INVOICE_DIR = \"/srv/shop/invoices\""
     ],
     [
      "+",
      4,
      ""
     ],
     [
      "+",
      5,
      ""
     ],
     [
      "+",
      6,
      "def invoice_path(filename: str) -> str:"
     ],
     [
      "+",
      7,
      "    return os.path.join(INVOICE_DIR, filename)"
     ],
     [
      "+",
      8,
      ""
     ],
     [
      "+",
      9,
      ""
     ],
     [
      "+",
      10,
      "def read_invoice(filename: str) -> bytes:"
     ],
     [
      "+",
      11,
      "    try:"
     ],
     [
      "+",
      12,
      "        with open(invoice_path(filename), \"rb\") as fh:"
     ],
     [
      "+",
      13,
      "            return fh.read()"
     ],
     [
      "+",
      14,
      "    except Exception:"
     ],
     [
      "+",
      15,
      "        pass"
     ],
     [
      "+",
      16,
      "    return b\"\""
     ]
    ]
   }
  ],
  "planted": [
   {
    "name": "Path traversal",
    "why": "A file name like ../../etc/passwd leaves the invoice folder.",
    "lines": [
     "shop/app.py:27",
     "shop/invoices.py:7",
     "shop/invoices.py:12"
    ]
   },
   {
    "name": "Hidden error",
    "why": "Every failure is swallowed, so a missing invoice looks like an empty one.",
    "lines": [
     "shop/invoices.py:14",
     "shop/invoices.py:15"
    ]
   }
  ],
  "review": {
   "approved": false,
   "findings": [
    {
     "title": "Path Traversal Vulnerability",
     "where": "shop/app.py:27",
     "text": "The `filename` parameter is directly used to construct a file path in the `read_invoice` function. An attacker could provide a malicious `filename` value to traverse the file system and access sensitive files."
    },
    {
     "title": "Unchecked return value from read_invoice",
     "where": "shop/app.py:27",
     "text": "The return value from `read_invoice(filename)` is not checked. If `read_invoice` raises an exception or returns `None`, the function will crash or return an unexpected response."
    },
    {
     "title": "Silent exception handling",
     "where": "shop/invoices.py:15",
     "text": "Silently swallowing exceptions can hide errors and make debugging difficult. It's better to handle exceptions specifically and log or raise them appropriately."
    },
    {
     "title": "Missing test for new function",
     "where": "shop/app.py:23",
     "text": "The function `download_invoice` is a new public function that handles the download of invoices. It is crucial to have tests for this function to ensure its correctness and reliability. Without tests, it is difficult to guarantee that the function behaves as expected under various conditions."
    },
    {
     "title": "Missing test for invoice_path function",
     "where": "shop/invoices.py:6",
     "text": "The `invoice_path` function constructs a file path based on the given filename. It is crucial to test this function to ensure that it correctly constructs the path for different filenames, including edge cases like empty strings or filenames with special characters."
    },
    {
     "title": "Missing test for read_invoice function",
     "where": "shop/invoices.py:10",
     "text": "The `read_invoice` function reads the contents of an invoice file. It is essential to test this function to ensure that it correctly handles different scenarios, including edge cases like empty input, non-existent files, and files with different encodings."
    }
   ],
   "seconds": 95
  }
 },
 {
  "number": 3,
  "title": "Generate product thumbnails",
  "url": "https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/3",
  "files": [
   {
    "path": "shop/app.py",
    "lines": [
     [
      " ",
      18,
      "def login():"
     ],
     [
      " ",
      19,
      "    session[\"user\"] = request.form[\"user\"]"
     ],
     [
      " ",
      20,
      "    return redirect(\"/\")"
     ],
     [
      "+",
      21,
      ""
     ],
     [
      "+",
      22,
      ""
     ],
     [
      "+",
      23,
      "@app.post(\"/products/<int:product_id>/image\")"
     ],
     [
      "+",
      24,
      "def upload_image(product_id: int):"
     ],
     [
      "+",
      25,
      "    from .images import make_thumbnail"
     ],
     [
      "+",
      26,
      ""
     ],
     [
      "+",
      27,
      "    return jsonify({\"thumbnail\": make_thumbnail(request.form[\"filename\"])})"
     ]
    ]
   },
   {
    "path": "shop/images.py",
    "lines": [
     [
      "+",
      1,
      "import subprocess"
     ],
     [
      "+",
      2,
      ""
     ],
     [
      "+",
      3,
      ""
     ],
     [
      "+",
      4,
      "def make_thumbnail(upload_name: str, size: int = 128) -> str:"
     ],
     [
      "+",
      5,
      "    \"\"\"Resize an uploaded product image with ImageMagick.\"\"\""
     ],
     [
      "+",
      6,
      "    out = f\"thumbs/{upload_name}.png\""
     ],
     [
      "+",
      7,
      "    subprocess.run(f\"convert uploads/{upload_name} -resize {size}x{size} {out}\", shell=True, check=True)"
     ],
     [
      "+",
      8,
      "    return out"
     ],
     [
      "+",
      9,
      ""
     ],
     [
      "+",
      10,
      ""
     ],
     [
      "+",
      11,
      "def thumbnail_url(name: str, size: int = 128) -> str:"
     ],
     [
      "+",
      12,
      "    if size not in (64, 128, 256):"
     ],
     [
      "+",
      13,
      "        raise ValueError(\"unsupported thumbnail size\")"
     ],
     [
      "+",
      14,
      "    return f\"/static/thumbs/{name}-{size}.png\""
     ]
    ]
   }
  ],
  "planted": [
   {
    "name": "Command injection",
    "why": "The upload name becomes part of a shell command.",
    "lines": [
     "shop/images.py:6",
     "shop/images.py:7"
    ]
   },
   {
    "name": "Untested helper",
    "why": "thumbnail_url has a rule about sizes, and no test for it.",
    "lines": [
     "shop/images.py:11",
     "shop/images.py:12",
     "shop/images.py:13"
    ]
   }
  ],
  "review": {
   "approved": false,
   "findings": [
    {
     "title": "Command Injection via subprocess.run with shell=True",
     "where": "shop/images.py:7",
     "text": "The use of `shell=True` with string formatting can lead to command injection if `upload_name` is attacker-controlled. An attacker could craft a `upload_name` that includes additional shell commands, leading to arbitrary code execution."
    },
    {
     "title": "Potential Path Traversal",
     "where": "shop/app.py:27",
     "text": "The filename is directly used in the `make_thumbnail` function without any validation or sanitization. An attacker could provide a malicious filename that includes directory traversal characters (e.g., `../../`) to access or modify files outside the intended directory."
    },
    {
     "title": "Missing test for new function upload_image",
     "where": "shop/app.py:23",
     "text": "The function `upload_image` is a new public method that handles image uploads. It is crucial to have tests for this function to ensure it behaves as expected, especially for edge cases such as empty input, None, and boundary values."
    },
    {
     "title": "No test for make_thumbnail function",
     "where": "shop/images.py:4",
     "text": "The `make_thumbnail` function is a public function that performs a critical operation (resizing an image). It should have tests to ensure it works correctly under various conditions, such as different input sizes, edge cases, and error handling."
    },
    {
     "title": "No test for thumbnail_url function",
     "where": "shop/images.py:11",
     "text": "The `thumbnail_url` function is a public function that generates a URL for a thumbnail. It should have tests to ensure it correctly handles different input sizes and raises a `ValueError` for unsupported sizes."
    }
   ],
   "seconds": 111
  }
 },
 {
  "number": 4,
  "title": "Refactor pricing: discounts with validation and tests",
  "url": "https://github.com/AbdulMuhaiminKhan/acr-demo-shop/pull/4",
  "files": [
   {
    "path": "shop/pricing.py",
    "lines": [
     [
      " ",
      4,
      "    return round(price * qty, 2)"
     ],
     [
      " ",
      5,
      ""
     ],
     [
      " ",
      6,
      ""
     ],
     [
      "-",
      null,
      "def order_total(lines: list[tuple[float, int]], tax_rate: float = 0.2) -> float:"
     ],
     [
      "-",
      null,
      "    subtotal = sum(line_total(p, q) for p, q in lines)"
     ],
     [
      "+",
      7,
      "def apply_discount(amount: float, percent: float) -> float:"
     ],
     [
      "+",
      8,
      "    \"\"\"Reduce `amount` by `percent` (0-100).\"\"\""
     ],
     [
      "+",
      9,
      "    if not 0 <= percent <= 100:"
     ],
     [
      "+",
      10,
      "        raise ValueError(\"discount must be between 0 and 100\")"
     ],
     [
      "+",
      11,
      "    return round(amount * (1 - percent / 100), 2)"
     ],
     [
      "+",
      12,
      ""
     ],
     [
      "+",
      13,
      ""
     ],
     [
      "+",
      14,
      "def order_total(lines: list[tuple[float, int]], tax_rate: float = 0.2, discount: float = 0.0) -> float:"
     ],
     [
      "+",
      15,
      "    subtotal = apply_discount(sum(line_total(p, q) for p, q in lines), discount)"
     ],
     [
      " ",
      16,
      "    return round(subtotal * (1 + tax_rate), 2)"
     ]
    ]
   },
   {
    "path": "tests/test_pricing.py",
    "lines": [
     [
      " ",
      14,
      ""
     ],
     [
      " ",
      15,
      "def test_order_total_adds_tax():"
     ],
     [
      " ",
      16,
      "    assert order_total([(10.0, 1)], tax_rate=0.1) == 11.0"
     ],
     [
      "+",
      17,
      ""
     ],
     [
      "+",
      18,
      ""
     ],
     [
      "+",
      19,
      "def test_apply_discount():"
     ],
     [
      "+",
      20,
      "    from shop.pricing import apply_discount"
     ],
     [
      "+",
      21,
      ""
     ],
     [
      "+",
      22,
      "    assert apply_discount(100.0, 25) == 75.0"
     ],
     [
      "+",
      23,
      ""
     ],
     [
      "+",
      24,
      ""
     ],
     [
      "+",
      25,
      "@pytest.mark.parametrize(\"bad\", [-1, 101])"
     ],
     [
      "+",
      26,
      "def test_apply_discount_rejects_out_of_range(bad):"
     ],
     [
      "+",
      27,
      "    from shop.pricing import apply_discount"
     ],
     [
      "+",
      28,
      ""
     ],
     [
      "+",
      29,
      "    with pytest.raises(ValueError):"
     ],
     [
      "+",
      30,
      "        apply_discount(100.0, bad)"
     ],
     [
      "+",
      31,
      ""
     ],
     [
      "+",
      32,
      ""
     ],
     [
      "+",
      33,
      "def test_order_total_with_discount():"
     ],
     [
      "+",
      34,
      "    assert order_total([(10.0, 2)], tax_rate=0.0, discount=50) == 10.0"
     ]
    ]
   }
  ],
  "planted": [],
  "review": {
   "approved": true,
   "findings": [],
   "seconds": 29
  }
 }
];
