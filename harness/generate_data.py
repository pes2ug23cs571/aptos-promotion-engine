import json
from pathlib import Path

def cases():
    out=[]
    # Eight different overlap graphs: the largest individual saving is
    # inferior to two or more mutually compatible smaller applications.
    for i, (large, left, right) in enumerate([
        ('ab','ac','bd'), ('abc','ad','be'), ('abc','ad','bce'),
        ('abcd','ae','bcf'), ('abc','abde','cf'), ('abcd','abef','cdg'),
        ('abcde','abf','cdeg'), ('abcdef','abcg','defh')]):
        skus=sorted(set(large+left+right))
        cart=[{'sku':sku,'price':1000,'quantity':1} for sku in skus]
        rules=[{'id':rid,'type':'bundle','items':list(items),'bundle_price':len(items)*1000-saving}
               for rid,items,saving in [('largest',large,900),('left',left,600),('right',right,600)]]
        out.append({'cart':cart,'rules':rules,'expected':len(skus)*1000-1200})
    out.append({'cart':[{'sku':'shirt','price':2000,'quantity':2},{'sku':'cap','price':1000,'quantity':1}], 'rules':[{'id':'X','type':'bogo','buy_sku':'shirt','get_sku':'cap','x':2,'y':1},{'id':'Y','type':'percentage','sku':'shirt','percent':40}], 'expected':3400})
    for i in range(31):
        p=1000+i*10
        out.append({'cart':[{'sku':'a','price':p,'quantity':1}], 'rules':[{'id':'P','type':'percentage','percent':10,'group':'g'},{'id':'Q','type':'percentage','percent':20,'group':'g'}], 'expected':p-p*20//100})
    return out
if __name__=='__main__': Path(__file__).with_name('golden_carts.json').write_text(json.dumps(cases(),indent=2))
