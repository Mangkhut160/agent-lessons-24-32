from chatbi.retrieval.retriever import KnowledgeIndex, Retriever


def test_retrieve_tables_for_gmv():
    index = KnowledgeIndex()
    index.build()
    retriever = Retriever(index)
    q = "上周华东手机类 GMV 是多少？"
    bundle = retriever.retrieve(q)
    from chatbi.gateway.gateway import extract_slots

    bundle = retriever.boost_from_knowledge(bundle, extract_slots(q))
    names = set(bundle.table_names)
    assert {"orders", "order_items", "products", "categories"} <= names
    cols = bundle.target_columns
    assert "subtotal" in cols.get("order_items", [])
    assert bundle.metrics
    assert bundle.metrics[0].metadata["name"] in ("GMV", "客单价", "成交订单数")


def test_entity_alignment_huawei():
    index = KnowledgeIndex()
    index.build()
    retriever = Retriever(index)
    bundle = retriever.retrieve("华威手机销量")
    texts = " ".join(h.metadata.get("canonical", "") for h in bundle.entities)
    assert "华为" in texts or any("华为" in (h.metadata.get("text") or "") for h in bundle.entities)
