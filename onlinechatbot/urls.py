from django.urls import include, path

from accounts.views import forgot_password, login, logout, register

from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path('About/', views.About, name='About'),
    path('event/', views.event, name='event'),
    path('exhibit/', views.exhibit, name='exhibit'),
    path('time/', views.time, name='time'),
    path('book/', views.book_ticket, name='book_ticket'),
    path('bookings/', views.my_bookings, name='my_bookings'),
    path('bookings/<int:ticket_id>/update/', views.update_ticket, name='update_ticket'),
    path('bookings/<int:ticket_id>/cancel/', views.cancel_ticket, name='cancel_ticket'),
    path('accounts/', include('accounts.urls')),
    path('login/', login, name='login'),
    path('register/', register, name='register'),
    path('logout/', logout, name='logout'),
    path('forgot-password/', forgot_password, name='forgot_password'),
    path('our_terms/', views.our_terms, name='our_terms'),
    path('carrer/', views.carrer, name='carrer'),
    path('mission/', views.mission, name='mission'),
    path('partnerships/', views.partnerships, name='partnerships'),
    path('FAQ/', views.FAQ, name='FAQ'),
    path('booking_guide/', views.booking_guide, name='booking_guide'),
    path('Cacellation/', views.Cacellation, name='Cacellation'),
    path('cancellation/', views.Cacellation, name='cancellation'),
    path('site_map/', views.site_map, name='site_map'),
    path('Newsletter/', views.Newsletter, name='Newsletter'),
    path('Blog/', views.Blog, name='Blog'),
    path('Gallery/', views.Gallery, name='Gallery'),
    path('Offers/', views.Offers, name='Offers'),
    path('Privacy/', views.Privacy, name='Privacy'),
    # JSON APIs & Chatbot
    path('api/museum-info/', views.api_museum_info, name='api_museum_info'),
    path('api/tickets/', views.api_tickets, name='api_tickets'),
    path('api/tickets/<int:ticket_id>/cancel/', views.api_cancel_ticket, name='api_cancel_ticket'),
    path('api/chatbot/', views.api_chatbot, name='api_chatbot'),
    path('api/chatbot/webhook/', views.api_chatbot_webhook, name='api_chatbot_webhook'),
]
