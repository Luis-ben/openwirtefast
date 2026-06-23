from backend.app.trends import analyze_trend_items, parse_csv_items, parse_generic_rank, parse_qidian_rank, save_snapshot, seeded_trend_items


def test_parse_csv_items():
    items = parse_csv_items("rank,title,author,category,tags,intro,heat,url\n1,新书,A,玄幻,\"升级,热血\",简介,100,u")
    assert len(items) == 1
    assert items[0].tags == ["升级", "热血"]


def test_analyze_trend_items():
    items = parse_csv_items("rank,title,author,category,tags,intro,heat,url\n1,重生之后,A,都市,\"重生,爽文\",主角逆袭,100,u")
    analysis = analyze_trend_items(items)
    assert analysis["sample_size"] == 1
    assert "market_reading" in analysis
    assert "reader_hooks" in analysis
    assert "creation_angles" in analysis
    assert "source_quality" in analysis
    assert "signal_cards" in analysis
    assert "opportunity_gaps" in analysis


def test_parse_qidian_rank_sample():
    html = """
    <div class="book-mid-info">
      <h2><a href="//book.qidian.com/info/1">万界新书</a></h2>
      <p class="author"><a>作者甲</a><a>玄幻</a><a>东方玄幻</a></p>
      <p class="intro">少年获得传承。</p>
    </div>
    """
    items = parse_qidian_rank(html)
    assert items[0].title == "万界新书"
    assert items[0].author == "作者甲"


def test_parse_generic_rank_sample():
    html = "<ul><li><a href='/book/1'>重生回到觉醒前</a><span>都市爽文</span></li></ul>"
    items = parse_generic_rank(html, "https://example.com/rank")
    assert items[0].title == "重生回到觉醒前"
    assert items[0].url == "https://example.com/book/1"


def test_seeded_trend_items():
    items = seeded_trend_items()
    assert len(items) >= 30
    assert items[0].rank == 1


def test_save_snapshot_note(tmp_path):
    from sqlmodel import Session, SQLModel, create_engine

    from backend.app.models import TrendSnapshot
    from backend.app.utils import safe_json_loads

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        snapshot = save_snapshot(session, "fallback", seeded_trend_items(), note="抓取失败")
        analysis = safe_json_loads(snapshot.analysis_json, {})

    assert analysis["note"] == "抓取失败"
