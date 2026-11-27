"""Exact search over eligible promotion applications; money is integer cents."""
from itertools import combinations, product
from collections import defaultdict


def allocate(amount, weights):
    total = sum(weights)
    if not 0 <= amount <= total: raise ValueError('invalid discount')
    if not total: return [0]*len(weights)
    out = [amount*w//total for w in weights]
    order = sorted(range(len(weights)), key=lambda i:(amount*weights[i]%total,i), reverse=True)
    for i in order[:amount-sum(out)]: out[i]+=1
    return out


def price(cart, rules, version=1, visits=0, blocked=()):
    units=[]
    for line in cart:
        for j in range(line['quantity']):
            units.append((line['sku'],line.get('category',''),line['price'],f"{line['sku']}#{len(units)+1}"))
    prices=[u[2] for u in units]; total=sum(prices)
    candidates=[]; reasons={}
    for r in sorted(rules,key=lambda r:r['id']):
        rid=r['id']; kind=r['type']; eligible=tuple(i for i,u in enumerate(units) if (not r.get('sku') or u[0]==r['sku']) and (not r.get('category') or u[1]==r['category']))
        if rid in blocked: reasons[rid]='customer_limit'; continue
        if kind=='nth_visit' and visits!=r['nth']: reasons[rid]='visit_ineligible'; continue
        if kind=='threshold' and total<r['threshold']: reasons[rid]='threshold_not_met'; continue
        options=[]
        if kind in ('percentage','fixed'):
            for i in eligible:
                saving=prices[i]*r['percent']//100 if kind=='percentage' else min(prices[i],r['amount'])
                options.append(((i,),saving))
        elif kind=='bogo':
            buy=r.get('buy_sku'); get=r.get('get_sku'); x=r['x']; y=r['y']
            if buy or get:
                for a in combinations([i for i in eligible if not buy or units[i][0]==buy],x):
                    for b in combinations([i for i in range(len(units)) if i not in a and (not get or units[i][0]==get)],y):
                        options.append((tuple(sorted(a+b)),sum(prices[i] for i in b)))
            else:
                for a in combinations(eligible,x+y): options.append((a,sum(sorted(prices[i] for i in a)[:y])))
        elif kind=='bundle':
            pools=[tuple(i for i,u in enumerate(units) if u[0]==sku) for sku in r['items']]
            for a in set(tuple(sorted(a)) for a in product(*pools) if len(set(a))==len(a)):
                options.append((a,max(0,sum(prices[i] for i in a)-r['bundle_price'])))
        elif kind in ('threshold','nth_visit','once_30_days'):
            options=[(tuple(range(len(units))),min(total,r['amount']))]
        else: raise ValueError('unknown rule type')
        for ids,saving in sorted(set(options)):
            if saving: candidates.append((r,ids,saving))
        if not any(c[0]['id']==rid for c in candidates): reasons[rid]='not_eligible'
    candidates.sort(key=lambda c:(-c[2],-c[0].get('priority',0),c[0]['id'],c[1]))
    # Explicit stack avoids recursion limits. Upper bound ignores conflicts (safe).
    suffix=[0]*(len(candidates)+1)
    for i in range(len(candidates)-1,-1,-1): suffix[i]=suffix[i+1]+candidates[i][2]
    best=-1; best_key=None; chosen=[]
    stack=[(0,0,0,{},(),tuple(prices))]
    while stack:
        pos,saving,mask,groups,selected,remaining=stack.pop()
        if min(total,saving+suffix[pos])<best: continue
        if pos==len(candidates):
            key=tuple(sorted((-candidates[j][0].get('priority',0),candidates[j][0]['id'],candidates[j][1]) for j in selected))
            if saving>best or (saving==best and (best_key is None or key<best_key)):
                best,best_key,chosen=saving,key,selected
            continue
        r,ids,nominal=candidates[pos]; group=r.get('group'); bits=sum(1<<i for i in ids); nonstack=not r.get('stackable',False)
        stack.append((pos+1,saving,mask,groups,selected,remaining))
        if nonstack and mask&bits: continue
        if group and group in groups and groups[group]!=r['id']: continue
        actual=min(nominal,sum(remaining[i] for i in ids))
        if not actual: continue
        parts=allocate(actual,[remaining[i] for i in ids]); rem=list(remaining)
        for i,d in zip(ids,parts): rem[i]-=d
        stack.append((pos+1,saving+actual,mask|bits if nonstack else mask,{**groups,**({group:r['id']} if group else {})},selected+(pos,),tuple(rem)))
    remaining=prices[:]; applied=[]; selected_rules=set(); groups={}
    for j in chosen:
        r,ids,nominal=candidates[j]; actual=min(nominal,sum(remaining[i] for i in ids))
        for i,d in zip(ids,allocate(actual,[remaining[i] for i in ids])): remaining[i]-=d
        applied.append({'rule':r['id'],'units':[units[i][3] for i in ids],'saving':actual}); selected_rules.add(r['id'])
        if r.get('group'): groups[r['group']]=r['id']
    rejected=[{'rule':r['id'],'reason':reasons.get(r['id'], 'exclusive_with '+groups[r['group']] if r.get('group') in groups else 'worse_total')} for r in sorted(rules,key=lambda r:r['id']) if r['id'] not in selected_rules]
    lines=[]; offset=0
    for line in cart:
        n=line['quantity']; paid=sum(remaining[offset:offset+n]); original=n*line['price']; lines.append({'sku':line['sku'],'original':original,'discount':original-paid,'paid':paid,'unit_paid':remaining[offset:offset+n]}); offset+=n
    return {'original_total':total,'discount':best,'final_total':total-best,'lines':lines,'trace':{'version':version,'applied':applied,'rejected':rejected}}
