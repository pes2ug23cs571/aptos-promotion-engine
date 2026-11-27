from app.pricing import price

def test_combined_sku_category_and_rejected_trace():
    cart=[{'sku':'A','category':'X','price':1000,'quantity':1},{'sku':'A','category':'Y','price':1000,'quantity':1}]
    rules=[{'id':'a','type':'fixed','sku':'A','category':'X','amount':100},{'id':'b','type':'fixed','sku':'B','amount':100}]
    result=price(cart,rules)
    assert result['final_total']==1900
    assert result['trace']['rejected']==[{'rule':'b','reason':'not_eligible'}]

def test_500_rules_trace():
    cart=[{'sku':f'p{i}','price':1000,'quantity':1} for i in range(30)]
    rules=[{'id':f'r{i}','type':'fixed','sku':f'irrelevant{i}','amount':1} for i in range(499)]+[{'id':'offer','type':'once_30_days','amount':100}]
    result=price(cart,rules)
    assert result['final_total']==29900
    assert len(result['trace']['rejected'])==499
    assert price(cart,rules,blocked=['offer'])['final_total']==30000
