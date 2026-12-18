
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.http import JsonResponse
from .models import Item, ConsiderationItem, Favorite, PurchaseItem, ItemAdditionalImage
from django.db import transaction, IntegrityError
from django.contrib.admin.views.decorators import staff_member_required
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from functools import wraps


# --- 一般ユーザー専用 ---
def user_only(view_func):
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.is_staff:
            return redirect('closet:admin_menu')
        return view_func(request, *args, **kwargs)
    return wrapper


# --- 認証・トップ ---
def top(request):
    if request.user.is_staff:
        return redirect('closet:admin_menu')

    if request.user.is_authenticated:
        return render(request, 'closet/top_logged_in.html')

    return render(request, 'closet/top.html')


def login_view(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')

        users = User.objects.filter(email__iexact=email).order_by('id')
        user = next(
            (u for u in users if u.check_password(password)),
            None
        )

        if user is not None:
            login(request, user)
            return redirect('closet:top')

        messages.error(
            request,
            "メールアドレスまたはパスワードが正しくありません。"
        )

    return render(request, 'closet/login.html')


def signup(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        password_confirm = request.POST.get('password_confirm', '')

        # 必須項目の確認
        if not email or not username or not password or not password_confirm:
            return render(
                request,
                'signup.html',
                {'error': ['すべての項目を入力してください。']}
            )

        # メールアドレスの重複確認
        if User.objects.filter(email__iexact=email).exists():
            return render(
                request,
                'signup.html',
                {'error': ['このメールアドレスはすでに登録されています。']}
            )

        # ユーザー名の重複確認
        if User.objects.filter(username=username).exists():
            return render(
                request,
                'signup.html',
                {'error': ['このユーザー名はすでに使用されています。']}
            )

        # パスワードの一致確認
        if password != password_confirm:
            return render(
                request,
                'signup.html',
                {'error': ['パスワードが一致しません。']}
            )

        # Djangoのパスワード要件を確認
        try:
            validate_password(
                password,
                user=User(username=username, email=email)
            )
        except ValidationError as e:
            return render(
                request,
                'signup.html',
                {'error': e.messages}
            )

        # ユーザーを作成
        try:
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password
            )

        except IntegrityError:
            # 同時送信などで重複登録になった場合
            if User.objects.filter(username=username).exists():
                error_message = 'このユーザー名はすでに使用されています。'
            elif User.objects.filter(email__iexact=email).exists():
                error_message = 'このメールアドレスはすでに登録されています。'
            else:
                error_message = '登録処理に失敗しました。もう一度お試しください。'

            return render(
                request,
                'signup.html',
                {'error': [error_message]}
            )

        # 登録したユーザーを自動ログインさせる
        login(request, user)

        return redirect('closet:signup_complete')

    return render(request, 'signup.html')


def signup_complete(request):
    return render(request, 'closet/signup_complete.html')


def logout_view(request):
    logout(request)
    return redirect('closet:top')


def item_search(request):
    trending_tags = [
        '骨格ウェーブ',
        '骨格ストレート',
        '骨格ナチュラル',
        'イエベ',
        'ブルベ',
    ]

    category_tags = [
        'ウエストゴム',
        '体型カバー',
        '着回し',
        'カジュアル',
        'きれいめ',
    ]

    return render(request, 'closet/item_search.html', {
        'trending_tags': trending_tags,
        'category_tags': category_tags,
    })


# --- 詳細・検索・お気に入り ---
def item_detail(request, pk):
    item = get_object_or_404(Item, pk=pk)

    is_favorite = Favorite.objects.filter(
        user=request.user,
        item=item
    ).exists() if request.user.is_authenticated else False

    return render(
        request,
        'closet/item_detail.html',
        {
            'item': item,
            'is_favorite': is_favorite
        }
    )


def search_results(request):
    items = Item.objects.filter(is_published=True)

    tags = request.GET.getlist("tag")
    tags = [
        word.strip()
        for tag in tags
        for word in tag.replace("+", " ").split()
        if word.strip()
    ]

    category = request.GET.get("category", "").strip()

    for tag in tags:
        items = items.filter(
            Q(item_name__icontains=tag) |
            Q(brand_name__icontains=tag) |
            Q(description__icontains=tag) |
            Q(details_text__icontains=tag) |
            Q(kokkaku__icontains=tag) |
            Q(personal_color__icontains=tag) |
            Q(style__icontains=tag) |
            Q(free_tags__icontains=tag)
        )

    if category:
        items = items.filter(category=category)

    items = items.order_by("-id")

    paginator = Paginator(items, 10)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(request, "closet/search_results.html", {
        "items": page_obj,
        "page_obj": page_obj,
        "tags": tags,
        "category": category,
    })


@login_required
@user_only
def toggle_favorite(request, item_id):
    item = get_object_or_404(Item, id=item_id)

    favorite, created = Favorite.objects.get_or_create(
        user=request.user,
        item=item
    )

    if not created:
        favorite.delete()
        is_favorite = False
    else:
        is_favorite = True

    return JsonResponse({
        'status': 'success',
        'is_favorite': is_favorite
    })


@login_required
@user_only
def favorite_list(request):
    favorites = Favorite.objects.filter(user=request.user)

    return render(
        request,
        'closet/favorite_list.html',
        {'favorites': favorites}
    )


@login_required
@user_only
def remove_favorite(request, item_id):
    Favorite.objects.filter(
        user=request.user,
        item_id=item_id
    ).delete()

    return redirect('closet:favorite_list')


# --- 検討リスト ---
@login_required
@user_only
def add_to_consideration(request, item_id):
    if request.method == 'POST':
        item = get_object_or_404(Item, id=item_id)

        size = request.POST.get('size') or '未選択'
        color = request.POST.get('color') or '未選択'
        quantity = request.POST.get('quantity') or 1

        ConsiderationItem.objects.create(
            user=request.user,
            item=item,
            size=size,
            color=color,
            quantity=quantity
        )

    return redirect('closet:consideration_list')


@login_required
@user_only
def favorite_to_purchase(request, item_id):
    favorite = get_object_or_404(
        Favorite,
        user=request.user,
        item_id=item_id
    )

    ConsiderationItem.objects.create(
        user=request.user,
        item=favorite.item,
        size='未選択',
        color=favorite.item.color or '未選択',
        quantity=1
    )

    return redirect('closet:purchase_list')


@login_required
@user_only
def remove_from_consideration(request, item_id):
    ConsiderationItem.objects.filter(
        item_id=item_id,
        user=request.user
    ).delete()

    return redirect('closet:consideration_list')


@login_required
@user_only
def consideration_list(request):
    considerations = ConsiderationItem.objects.filter(
        user=request.user
    ).order_by('-id')

    total_price = sum(
        c.item.price * int(c.quantity)
        for c in considerations
    )

    return render(
        request,
        'closet/consideration_list.html',
        {
            'considerations': considerations,
            'total_price': total_price
        }
    )


# --- 購入処理 ---
@login_required
@user_only
def buy_items(request):
    considerations = ConsiderationItem.objects.filter(
        user=request.user
    )

    if not considerations.exists():
        return redirect('closet:consideration_list')

    with transaction.atomic():
        for c_item in considerations:
            PurchaseItem.objects.create(
                user=request.user,
                item=c_item.item,
                size=c_item.size,
                color=c_item.color,
                price_at_purchase=c_item.item.price
            )

        considerations.delete()

    return redirect('closet:purchase_complete')


@login_required
@user_only
def move_to_purchase(request, item_id):
    c_item = get_object_or_404(
        ConsiderationItem,
        id=item_id,
        user=request.user
    )

    PurchaseItem.objects.create(
        user=c_item.user,
        item=c_item.item,
        size=c_item.size,
        color=c_item.color,
    )

    c_item.delete()

    return redirect('closet:purchase_list')


@login_required
@user_only
def purchase_list(request):
    items = ConsiderationItem.objects.filter(
        user=request.user
    ).order_by('-id')

    return render(
        request,
        'closet/purchase_list.html',
        {'items': items}
    )


@login_required
@user_only
def purchase_complete(request):
    request.session['cart'] = []
    request.session.modified = True

    return render(
        request,
        'closet/purchase_complete.html'
    )


# --- その他：管理者機能 ---

# 新規アイテム登録
@staff_member_required
def item_register(request):
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        price_text = request.POST.get('price', '').strip()
        image = request.FILES.get('image')

        errors = []

        if not name:
            errors.append("商品名を入力してください。")

        if not price_text:
            errors.append("価格を入力してください。")
            price = None
        else:
            try:
                price = int(price_text)
            except ValueError:
                price = None
                errors.append("価格は数字で入力してください。")

        if not image:
            errors.append("商品画像を登録してください。")

        if errors:
            for error in errors:
                messages.error(request, error)

            return render(
                request,
                'closet/item_register.html',
                {
                    'form_data': request.POST,
                    'selected_kokkaku': request.POST.getlist('kokkaku'),
                    'selected_personal_color': request.POST.getlist('personal_color'),
                    'selected_style': request.POST.getlist('style'),
                }
            )

        kokkaku_value = ','.join(request.POST.getlist('kokkaku'))
        personal_color_value = ','.join(
            request.POST.getlist('personal_color')
        )
        style_value = ','.join(request.POST.getlist('style'))
        free_tags_value = request.POST.get('free_tags', '')

        with transaction.atomic():
            item = Item.objects.create(
                item_name=name,
                brand_name=request.POST.get('brand', ''),
                price=price,
                color=request.POST.get('color', ''),
                image=image,
                category=request.POST.get('category', ''),
                description=request.POST.get('description', ''),
                details_text=request.POST.get('details_text', ''),
                detail_image=request.FILES.get('detail_image'),
                free_tags=free_tags_value,
                personal_color=personal_color_value,
                style=style_value,
                kokkaku=kokkaku_value,
            )

            for image_file in request.FILES.getlist('additional_images'):
                ItemAdditionalImage.objects.create(
                    item=item,
                    image=image_file,
                    image_type=1,
                )

        messages.success(request, 'アイテムを登録しました。')
        return redirect('closet:inventory_manage')

    return render(request, 'closet/item_register.html')


@staff_member_required
def inventory_manage(request):
    items = Item.objects.all()

    return render(
        request,
        'inventory_manage.html',
        {
            'items': items,
            'messages': messages.get_messages(request),
        }
    )


@staff_member_required
def update_publish_status(request, item_id):
    if request.method != 'POST':
        return JsonResponse(
            {'status': 'error'},
            status=405
        )

    item = get_object_or_404(Item, id=item_id)

    item.is_published = request.POST.get('is_published') == 'true'
    item.save()

    item.refresh_from_db()

    return JsonResponse({
        'status': 'success',
        'is_published': item.is_published,
        'message': '公開設定を変更しました。'
    })


def admin_login(request):
    if request.method == 'POST':
        u = request.POST.get('username')
        p = request.POST.get('password')

        user = authenticate(
            request,
            username=u,
            password=p
        )

        if user is not None and user.is_staff:
            login(request, user)
            return redirect('closet:admin_menu')

        messages.error(
            request,
            "管理者アカウントでログインしてください。"
        )

    return render(
        request,
        'closet/admin_login.html'
    )


@staff_member_required
def admin_menu(request):
    return render(request, 'admin_menu.html')


@staff_member_required
@require_POST
def item_delete(request, item_id):
    item = get_object_or_404(Item, id=item_id)
    item.delete()

    return JsonResponse({
        'status': 'success'
    })


@staff_member_required
def admin_item_list(request):
    items = Item.objects.all()

    paginator = Paginator(items, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(
        request,
        'admin_item_list.html',
        {
            'items': page_obj,
            'page_obj': page_obj,
            'item_count': items.count(),
        }
    )


@login_required
@user_only
def password_change(request):
    if request.method == 'POST':
        current_password = request.POST.get('current_password')
        new_password = request.POST.get('new_password')
        new_password_confirm = request.POST.get('new_password_confirm')

        if not request.user.check_password(current_password):
            return render(
                request,
                'password_change.html',
                {'error': ['現在のパスワードが正しくありません。']}
            )

        if not new_password:
            return render(
                request,
                'password_change.html',
                {'error': ['新しいパスワードを入力してください。']}
            )

        if new_password != new_password_confirm:
            return render(
                request,
                'password_change.html',
                {'error': ['新しいパスワードが一致しません。']}
            )

        try:
            validate_password(new_password, user=request.user)
        except ValidationError as e:
            return render(
                request,
                'password_change.html',
                {'error': e.messages}
            )

        request.user.set_password(new_password)
        request.user.save()

        login(request, request.user)

        return redirect('closet:mypage')

    return render(
        request,
        'password_change.html'
    )


@login_required
@user_only
def email_change(request):
    if request.method == 'POST':
        new_email = request.POST.get(
            'new_email',
            ''
        ).strip()

        if not new_email:
            messages.error(
                request,
                '新しいメールアドレスを入力してください。'
            )
            return redirect('closet:email_change')

        if User.objects.filter(
            email=new_email
        ).exclude(
            pk=request.user.pk
        ).exists():
            messages.error(
                request,
                'このメールアドレスはすでに使用されています。'
            )
            return redirect('closet:email_change')

        request.user.email = new_email
        request.user.save()

        messages.success(
            request,
            'メールアドレスを変更しました。'
        )

        return redirect('closet:mypage')

    return render(
        request,
        'email_change.html'
    )


@login_required
@user_only
def mypage(request):
    return render(
        request,
        'mypage.html'
    )


# アイテム編集
@staff_member_required
def item_edit(request, pk):
    item = get_object_or_404(
        Item,
        pk=pk
    )

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        price_text = request.POST.get('price', '').strip()

        errors = []

        if not name:
            errors.append("商品名を入力してください。")

        if not price_text:
            errors.append("価格を入力してください。")
            price = None
        else:
            try:
                price = int(price_text)
            except ValueError:
                price = None
                errors.append("価格は数字で入力してください。")

        if errors:
            for error in errors:
                messages.error(request, error)

            return render(
                request,
                'closet/item_edit.html',
                {
                    'item': item,
                    'form_data': request.POST,
                    'selected_kokkaku': request.POST.getlist('kokkaku'),
                    'selected_personal_color': request.POST.getlist('personal_color'),
                    'selected_style': request.POST.getlist('style'),
                }
            )

        with transaction.atomic():
            item.item_name = name
            item.brand_name = request.POST.get('brand', '')
            item.price = price
            item.color = request.POST.get('color', '')
            item.description = request.POST.get('description', '')
            item.details_text = request.POST.get('details_text', '')
            item.category = request.POST.get('category', '')

            item.kokkaku = ','.join(
                request.POST.getlist('kokkaku')
            )
            item.personal_color = ','.join(
                request.POST.getlist('personal_color')
            )
            item.style = ','.join(
                request.POST.getlist('style')
            )
            item.free_tags = request.POST.get('free_tags', '')

            if request.FILES.get('image'):
                item.image = request.FILES.get('image')

            if request.FILES.get('detail_image'):
                item.detail_image = request.FILES.get('detail_image')

            item.save()

            for image_file in request.FILES.getlist('additional_images'):
                ItemAdditionalImage.objects.create(
                    item=item,
                    image=image_file,
                    image_type=1,
                )

        messages.success(
            request,
            'アイテム情報を更新しました。'
        )

        return redirect('closet:inventory_manage')

    return render(
        request,
        'closet/item_edit.html',
        {'item': item}
    )


@login_required
@user_only
def username_edit(request):
    return render(request, 'username_edit.html')


@login_required
@user_only
def update_username(request):
    if request.method != 'POST':
        return redirect('closet:mypage')

    new_name = request.POST.get('new_username', '').strip()

    if not new_name:
        messages.error(request, 'ユーザー名を入力してください。')
        return redirect('closet:username_edit')

    if User.objects.filter(username=new_name).exclude(
        pk=request.user.pk
    ).exists():
        messages.error(request, 'このユーザー名はすでに使用されています。')
        return redirect('closet:username_edit')

    request.user.username = new_name
    request.user.save()

    messages.success(request, 'ユーザー名を変更しました。')
    return redirect('closet:mypage')


@staff_member_required
@require_POST
def delete_additional_image(request, image_id):
    image = get_object_or_404(
        ItemAdditionalImage,
        id=image_id
    )

    image.delete()

    return JsonResponse({
        'status': 'success'
    })


@staff_member_required
@require_POST
def delete_item_image(request, image_id):
    image = get_object_or_404(
        ItemAdditionalImage,
        pk=image_id
    )

    image.delete()

    return JsonResponse({
        'status': 'success'
    })
