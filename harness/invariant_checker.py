def check(result):
    assert sum(x['discount'] for x in result['lines'])==result['discount']
    assert sum(x['paid'] for x in result['lines'])==result['final_total']
    assert result['original_total']-result['discount']==result['final_total']
    assert all(x['paid']>=0 for x in result['lines'])
