FROM nginx:1.27.3-alpine

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf

WORKDIR /usr/share/nginx/html
COPY index.html app3d.js object_link_child.glb object_link_boy.glb ./
COPY vendor/ ./vendor/

EXPOSE 80
