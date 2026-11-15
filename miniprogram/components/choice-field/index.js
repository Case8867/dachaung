Component({
  properties: { label: String, options: { type: Array, value: [] }, value: { type: String, value: '' }, placeholder: { type: String, value: '请点此选择' }, disabled: Boolean },
  data: { selected: -1, display: '' },
  observers: { 'options,value': function(options, value) { const selected = (options || []).findIndex(x => String(x.id) === String(value)); this.setData({ selected, display: selected >= 0 ? options[selected].label : '' }); } },
  methods: { choose(e) { const index = Number(e.detail.value), item = this.data.options[index]; if (item) this.triggerEvent('change', { item, index, value: item.id }); } },
});
