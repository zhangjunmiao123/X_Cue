from cinebridge.core import Store
from cinebridge.featured import DoubanFeatured, douban_image_rel, valid_douban_image_rel


def test_douban_featured_item_shape_and_image_validation(tmp_path):
    source = DoubanFeatured(Store(tmp_path))
    item = source._item_from_search(
        {
            "id": "123",
            "title": "测试电影",
            "rate": "8.5",
            "cover": "https://img9.doubanio.com/view/photo/s_ratio_poster/public/p123.jpg",
            "directors": ["导演甲"],
            "casts": ["演员甲", "演员乙"],
        },
        1,
    )
    assert item["source"] == "douban"
    assert item["rating"] == 8.5
    assert item["directors"] == ["导演甲"]
    assert item["actors"] == ["演员甲", "演员乙"]
    assert item["poster"] == "/api/featured/image/douban/view/photo/s_ratio_poster/public/p123.jpg"
    assert douban_image_rel("https://img3.doubanio.com/view/photo/m_ratio_poster/public/p123.jpg").startswith(
        "view/photo/"
    )
    assert valid_douban_image_rel("view/photo/m_ratio_poster/public/p123.jpg")
    assert not valid_douban_image_rel("../subject/123")
