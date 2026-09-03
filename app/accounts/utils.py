from accounts.models import Account


def add_subaccounts(acc_list, filtered_list):
    result_tree = []
    for acc in filtered_list:
        parent_id = acc["pk"]
        if subaccounts := list(filter(lambda x: x["parent_id"] == parent_id, acc_list)):
            acc["subaccs"] = subaccounts
            for subacc in subaccounts:
                subacc["subaccs"] = add_subaccounts(acc_list, filter(lambda x: x["parent_id"] == subacc["pk"], acc_list))
        result_tree.append(acc)
    return result_tree


def make_account_tree(user, section=None):
    if section:
        accounts = (
            Account.objects.filter(results=section, user=user)
            .values("pk", "parent_id", "name", "order", "acc_type", "results")
            .order_by("order")
        )
    else:
        accounts = Account.objects.filter(user=user).values("pk", "parent_id", "name", "order", "results").order_by("order")

    acc_list = list(accounts)
    return add_subaccounts(acc_list, filter(lambda x: x["parent_id"] is None, acc_list))
