"""Contoh baris hasil scraper, disusun dari contoh di halaman dokumentasi masing-masing (dibaca 23 Desember 2026)."""

SHOPEE_AXERY = {
    "name": "Modul TP4056 Type C 1A Charger Proteksi", "price": 3500, "original_price": 5900, "discount_pct": 41, "currency": "IDR", "sold_count": 12400, "rating": 4.9, "rating_count": 3210,
    "location": "Kota Bandung", "is_mall": False, "shop_id": 123456789, "item_id": 22334455667, "url": "https://shopee.co.id/Modul-TP4056-Type-C-i.123456789.22334455667",
    "image_url": "https://down-id.img.susercontent.com/file/abc", "search_keyword": "tp4056 type c proteksi", "country": "id",
}
SHOPEE_XTRACTO = {
    "shop_id": 12345678, "item_id": 98765432100, "name": "Laptop Gaming ASUS ROG Strix G15", "url": "https://shopee.co.id/Laptop-Gaming-ASUS-ROG-i.12345678.98765432100", "image_url": "https://down-id.img.susercontent.com/file/x",
    "price": 14999000, "original_price": 17500000, "discount_pct": 14, "rating": 4.9, "rating_count": 312, "sold_count": 1200, "location": "Jakarta Barat", "is_mall": False, "currency": "IDR",
}
SHOPEE_DETAIL = {
    "shop_id": 196846900, "item_id": 11089699432, "title": "Modul MT3608 Step Up 2A", "currency": "IDR", "description": "Ukuran PCB: 36 x 17 x 14 mm\nInput 2-24V", "brand": None, "condition": 1,
    "price": 7500.0, "price_min": 7500.0, "price_max": 9500.0, "price_before_discount": None, "availability": "InStock", "stock": 31, "is_hide_stock": False, "sold": None, "historical_sold": None, "is_pre_order": False,
    "rating_star": 4.87, "rating_count": [55, 0, 0, 1, 5, 49], "total_ratings": 55,
    "images": ["https://down-id.img.susercontent.com/file/id-1", "https://down-id.img.susercontent.com/file/id-2"], "attributes": [{"name": "Panjang Produk", "value": "36 mm"}, {"name": "Lebar Produk", "value": "17 mm"}],
    "models": [{"model_id": 1, "name": "Micro USB", "price": None, "stock": None, "has_stock": True}, {"model_id": 2, "name": "Type C", "price": None, "stock": None, "has_stock": False}],
    "tier_variations": [{"name": "Port", "options": ["Micro USB", "Type C"]}], "shop_location": "KOTA BANDUNG", "shop": {"shopid": 196846900, "name": "RASYIDJAYA", "location": "KOTA BANDUNG", "rating_star": 4.84},
}
TOKOPEDIA_FATIH = {
    "type": "product", "id": 5764025272, "url": "https://www.tokopedia.com/usmarketid/celana-panjang-baseball",
    "source_context": {"seed_type": "search_query", "seed_value": "baseball", "source_url": "baseball"},
    "product_core": {"product_id": "5764025272", "product_title": "Celana Panjang Baseball Nike", "product_status": "ACTIVE", "product_condition": "NEW", "product_weight": 0.4, "product_weight_unit": "KILOGRAM"},
    "pricing_and_inventory": {"current_price": 310000, "current_price_display": "Rp310.000", "original_price_display": "", "discount_percentage": "", "stock_value": "11", "stock_text": ""},
    "media_assets": {"primary_image_url": "https://p16-images-sign-sg.tokopedia-static.net/a.jpg", "gallery": [{"media_type": "image", "image_url_original": "https://images.tokopedia.net/b.jpg", "image_url_thumbnail": "https://images.tokopedia.net/b-kecil.jpg"}], "videos": []},
    "performance_and_flags": {"rating": 4.8, "review_count": "6", "sold_count": "29", "sold_label": "29", "has_variant": True},
    "seller_and_platform_context": {"shop_id": "1303898", "shop_domain": "usmarketid", "shop_name": "USMARKET.ID", "shop_city": "Jakarta Pusat", "shop_tier": 3},
}
TOKOPEDIA_SHELFSCAN = {
    "id": "1", "url": "https://www.tokopedia.com/toko/sepatu-lari", "name": "Sepatu Lari", "price": 2529400, "priceText": "Rp2.529.400", "originalPriceText": "Rp3.000.000", "discountPercent": 16, "currency": "IDR",
    "shopId": "9", "shopName": "SALOMON Indonesia", "shopCity": "Jakarta Utara", "rating": 5, "reviewCount": 4, "soldCount": 17, "stock": 8, "inStock": True, "status": "ACTIVE", "condition": "NEW",
    "description": "Dimensi 28 x 17 mm", "images": ["https://images.tokopedia.net/a.jpg"], "variants": [{"name": "Hitam", "price": 1, "stock": 3}, {"name": "Putih", "price": 1, "stock": 0}], "weight": 1, "weightUnit": "KILOGRAM", "minOrder": 2, "detailsFetched": True,
}
LAZADA = {
    "record_type": "product", "record_id": "4799342542", "url": "https://www.lazada.co.id/products/pdp-i4799342542.html?spm=a", "title": "Saklar KCD1 2 Pin",
    "source_context": {"search_query": "saklar kcd1", "seed_type": "query", "seed_value": "saklar kcd1", "country": "ID"},
    "pricing": {"price": 1500, "price_text": "Rp1.500", "currency": "IDR"}, "seller": {"seller_id": "3", "seller_name": "Toko Saklar", "seller_location": "Banten"},
    "availability": {"in_stock": True, "stock_status": "default", "min_quantity": 1, "max_quantity": 5}, "media": {"primary_image_url": "https://img.lazcdn.com/a.png", "image_urls": ["https://img.lazcdn.com/a.png", "https://img.lazcdn.com/b.png"]},
    "metrics": {"rating": 4.9, "review_count": 120, "sales_count": 3500},
    "product": {"product_id": "4799342542", "variants": [{"variant_id": "2", "options": [{"property_name": "Warna", "value_name": "Merah"}], "is_selected": True, "availability": {"in_stock": True}}, {"variant_id": "3", "options": [{"property_name": "Warna", "value_name": "Hitam"}], "is_selected": False, "availability": {"in_stock": False}}],
                "description": "<p>Lubang panel 19 x 13&nbsp;mm</p><ul><li>10A</li></ul>", "attributes": {"highlights": "2 pin"}},
}
BLIBLI = {
    "sku": "APF-70017-00242", "name": "Kipas DC 12V 12cm", "status": "AVAILABLE", "url": "/p/kipas-dc-12v/ps--APF-70017-00242?ds=APF", "merchantName": "Toko Kipas", "location": "Kota Surabaya", "buyable": True, "preorder": False,
    "price": {"priceDisplay": "Rp15.999", "minPrice": 15999, "discount": 0, "listPrice": 17999, "salePrice": 15999, "isPriceRange": False}, "review": {"rating": 5, "count": 127, "absoluteRating": 4.8}, "soldCountTotal": 40,
    "images": ["https://www.static-src.com/a.jpg"], "_mode": "search", "_search_term": "kipas dc 12v",
}
ALIEXPRESS = {
    "query": "tp4056", "id": "3256810554614749", "title": "TP4056 Type-C 1A", "link": "https://www.aliexpress.us/item/3256810554614749.html", "image": "https://ae-pic-a1.aliexpress-media.com/kf/S.jpg", "images": ["https://ae-pic-a1.aliexpress-media.com/kf/S.jpg"],
    "rating": 4.9, "orders_count": 474, "pricing": {"sale_price": 12500, "original_price": 19000, "currency": "IDR"}, "store_name": "Shop1105233629 Store",
}
