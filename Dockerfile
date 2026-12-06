FROM nginx:1.31.0-alpine

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf

WORKDIR /usr/share/nginx/html
COPY index.html cosmetics.js chat_logic.js chat.js app3d.js object_link_child.glb object_link_boy.glb object_link_child_3ds.glb object_link_boy_3ds.glb object_link_child_remake.glb object_link_boy_remake.glb ./
COPY vendor/ ./vendor/

EXPOSE 80
